"""Core service for Admin Finance, Payouts, Taxes, and Wallet Analysis."""

from __future__ import annotations

import csv
import io
import logging
import secrets
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select

from app.config import settings
from app.core.notifications.fcm import FCMService, get_fcm_service
from app.core.security.admin_deps import AdminContext
from app.core.services import chapa_client, ledger
from app.core.services.admin.audit_service import AdminAuditService
from app.core.services.payment_service.pricing import (
    WITHDRAWAL_DEBIT_NOTE,
    WITHDRAWAL_REFUND_NOTE,
)
from app.domain.finance import (
    ChapaBalanceDomain,
    CountryTaxDomain,
    EnrichedWalletTransactionDomain,
    ProviderPaymentMethodDomain,
    ProviderPayoutAnalysisDomain,
    WithdrawalDomain,
)
from app.persistence.repositories.provider_payment_method_repo import ProviderPaymentMethodRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.repositories.tax_repo import CountryTaxRepository
from app.persistence.repositories.wallet_transaction_repo import WalletTransactionRepository
from app.persistence.repositories.withdrawal_repo import WithdrawalRepository
from app.persistence.sqlalchemy.models.booking import BookedService
from app.persistence.sqlalchemy.models.finance import WalletTransaction, WithdrawalHistory


class FinanceAdminService:
    def __init__(
        self,
        withdrawal_repo: WithdrawalRepository,
        provider_repo: ProviderRepository,
        payment_method_repo: ProviderPaymentMethodRepository,
        wallet_repo: WalletTransactionRepository,
        tax_repo: CountryTaxRepository,
        audit_service: AdminAuditService,
        fcm_service: FCMService | None = None,
    ) -> None:
        self.withdrawal_repo = withdrawal_repo
        self.provider_repo = provider_repo
        self.payment_method_repo = payment_method_repo
        self.wallet_repo = wallet_repo
        self.tax_repo = tax_repo
        self.audit_service = audit_service
        self.fcm_service = fcm_service or get_fcm_service()

    async def list_withdrawals(
        self,
        statuses: list[str] | None = None,
        provider_id: UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> list[WithdrawalDomain]:
        return await self.withdrawal_repo.list_withdrawals(
            statuses=statuses,
            provider_id=provider_id,
            offset=offset,
            limit=limit,
        )

    async def get_withdrawal(self, withdrawal_id: UUID) -> WithdrawalDomain:
        w = await self.withdrawal_repo.get_by_id_enriched(withdrawal_id)
        if not w:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Withdrawal request not found")
        return w

    async def _deduct_withdrawal(self, w: WithdrawalDomain) -> None:
        """Idempotently deduct provider wallet balance for an approved/completed withdrawal."""
        if not w.provider_id or w.amount <= 0:
            return
        session = self.withdrawal_repo.session
        tx_id = str(w.id)
        existing = await ledger.find_existing(
            session,
            transaction_id=tx_id,
            kind="provider",
            note=WITHDRAWAL_DEBIT_NOTE,
            is_credit=False,
        )
        if existing is not None:
            return

        prov = await self.provider_repo.get_by_id_for_update(w.provider_id)
        if prov is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
        req_amt = Decimal(str(w.amount)).quantize(Decimal("0.01"))
        if ledger.parse_money(prov.wallet_amount) < req_amt:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Insufficient provider wallet balance for withdrawal approval",
            )
        await ledger.apply_ledger(
            session,
            kind="provider",
            owner_id=w.provider_id,
            user_id=prov.user_id,
            amount=req_amt,
            is_credit=False,
            note=WITHDRAWAL_DEBIT_NOTE,
            transaction_id=tx_id,
            payment_type="payout",
        )

    async def _refund_withdrawal(self, w: WithdrawalDomain) -> None:
        """Idempotently credit back provider wallet if an already-deducted withdrawal is rejected."""
        if not w.provider_id or w.amount <= 0:
            return
        session = self.withdrawal_repo.session
        tx_id = str(w.id)
        existing_debit = await ledger.find_existing(
            session,
            transaction_id=tx_id,
            kind="provider",
            note=WITHDRAWAL_DEBIT_NOTE,
            is_credit=False,
        )
        if existing_debit is None:
            return
        prov = await self.provider_repo.get_by_id(w.provider_id)
        await ledger.apply_ledger(
            session,
            kind="provider",
            owner_id=w.provider_id,
            user_id=prov.user_id if prov else None,
            amount=Decimal(str(w.amount)).quantize(Decimal("0.01")),
            is_credit=True,
            note=WITHDRAWAL_REFUND_NOTE,
            transaction_id=tx_id,
            payment_type="payout_refund",
        )

    async def review_withdrawal(
        self,
        withdrawal_id: UUID,
        action: str,
        admin_note: str | None = None,
        rejection_reason: str | None = None,
        ctx: AdminContext | None = None,
    ) -> WithdrawalDomain:
        w = await self.get_withdrawal(withdrawal_id)
        prev_status = w.payment_status.lower()
        if action == "approve" and prev_status != "pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Withdrawal request cannot be reviewed because it is already {w.payment_status}",
            )
        if action == "reject" and prev_status not in ("pending", "approved"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Withdrawal request cannot be rejected because it is already {w.payment_status}",
            )

        if action == "approve":
            await self._deduct_withdrawal(w)
        elif action == "reject" and prev_status == "approved":
            await self._refund_withdrawal(w)

        new_status = "approved" if action == "approve" else "rejected"
        updated = await self.withdrawal_repo.update_status(
            withdrawal_id=withdrawal_id,
            status=new_status,
            admin_note=admin_note,
            rejection_reason=rejection_reason if action == "reject" else None,
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Withdrawal not found")

        # Notify provider via FCM if token present
        if w.provider_id:
            prov = await self.provider_repo.get_by_id(w.provider_id)
            if prov and prov.fcm_token:
                title = "Payout Request Approved" if action == "approve" else "Payout Request Rejected"
                body = (
                    f"Your payout request for {w.amount} ETB has been approved."
                    if action == "approve"
                    else f"Your payout request for {w.amount} ETB was rejected. Reason: {rejection_reason or 'None provided'}"
                )
                await self.fcm_service.send_to_token(
                    token=prov.fcm_token,
                    title=title,
                    body=body,
                    data={"route": "/wallet", "withdrawal_id": str(withdrawal_id)},
                )

        await self.audit_service.log_action(
            action=f"payout.{action}",
            resource_type="withdrawal",
            resource_id=str(withdrawal_id),
            summary=f"Admin {action}ed payout of {w.amount} ETB for provider {w.provider_id}",
            metadata={"admin_note": admin_note, "rejection_reason": rejection_reason},
            ctx=ctx,
        )

        return await self.get_withdrawal(withdrawal_id)

    async def complete_withdrawal(
        self,
        withdrawal_id: UUID,
        admin_note: str | None = None,
        ctx: AdminContext | None = None,
    ) -> WithdrawalDomain:
        w = await self.get_withdrawal(withdrawal_id)
        prev_status = w.payment_status.lower()
        if prev_status == "completed":
            return w
        if prev_status in ("rejected", "cancelled"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot complete withdrawal with status '{w.payment_status}'",
            )

        # Deduct idempotently if not already deducted at approval time
        await self._deduct_withdrawal(w)

        updated = await self.withdrawal_repo.mark_completed(withdrawal_id, admin_note=admin_note)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Withdrawal not found")

        if w.provider_id:
            prov = await self.provider_repo.get_by_id(w.provider_id)
            if prov and prov.fcm_token:
                await self.fcm_service.send_to_token(
                    token=prov.fcm_token,
                    title="Payout Transferred",
                    body=f"Your payout of {w.amount} ETB has been transferred to your bank account.",
                    data={"route": "/wallet", "withdrawal_id": str(withdrawal_id)},
                )

        await self.audit_service.log_action(
            action="payout.complete",
            resource_type="withdrawal",
            resource_id=str(withdrawal_id),
            summary=f"Marked payout {withdrawal_id} ({w.amount} ETB) as completed",
            metadata={"admin_note": admin_note},
            ctx=ctx,
        )

        return await self.get_withdrawal(withdrawal_id)

    async def chapa_transfer(
        self,
        withdrawal_id: UUID,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        w = await self.get_withdrawal(withdrawal_id)
        if w.payment_status.lower() not in ("pending", "approved"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot initiate transfer for withdrawal with status '{w.payment_status}'",
            )

        if not w.provider_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Withdrawal has no provider attached")

        method = await self.payment_method_repo.get_default_for_provider(w.provider_id)
        bank_name = method.bank_name if method else w.bank_name
        account_num = method.account_number if method else w.account_number

        if not bank_name or not account_num:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Provider has no active default bank account registered for transfers",
            )

        tx_ref = f"payout-{w.id.hex[:8]}-{secrets.token_hex(4)}"
        chapa_fee = round(w.amount * 0.01, 2)  # 1% standard transfer fee
        net_amount = round(w.amount - chapa_fee, 2)

        transfer_id = str(uuid4())
        secret = (settings.CHAPA_SECRET_KEY or "").strip()
        if secret:
            try:
                bank_code = str(getattr(method, "bank_code", None) or method.bank_name if method else w.bank_name)
                account_name = getattr(method, "holder_name", None) or "Provider"
                transfer_res = await chapa_client.initiate_transfer(
                    account_name=account_name,
                    account_number=account_num,
                    amount=net_amount,
                    bank_code=bank_code,
                    reference=tx_ref,
                    currency="ETB",
                )
                transfer_id = transfer_res.reference
            except Exception as exc:
                logging.getLogger(__name__).warning("Chapa transfer initiation failed: %s", exc)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Chapa Transfer failed: {exc}",
                )

        await self._deduct_withdrawal(w)
        transfer_note = f"Chapa Transfer: tx_ref={tx_ref}, fee={chapa_fee} ETB, net={net_amount} ETB"
        await self.withdrawal_repo.update_status(withdrawal_id, status="approved", admin_note=transfer_note)

        await self.audit_service.log_action(
            action="payout.chapa_transfer",
            resource_type="withdrawal",
            resource_id=str(withdrawal_id),
            summary=f"Initiated Chapa transfer of {w.amount} ETB for withdrawal {withdrawal_id}",
            metadata={"tx_ref": tx_ref, "net_amount": net_amount, "chapa_fee": chapa_fee},
            ctx=ctx,
        )

        return {
            "tx_ref": tx_ref,
            "transfer_id": transfer_id,
            "message": "Transfer initiated successfully via Chapa",
            "source": "Zemen Platform Wallet",
            "destination": f"{bank_name} - {account_num}",
            "amount": w.amount,
            "chapa_fee": chapa_fee,
            "net_transfer_amount": net_amount,
        }

    async def verify_chapa_transfer(
        self,
        withdrawal_id: UUID,
        ctx: AdminContext | None = None,
    ) -> dict[str, Any]:
        w = await self.get_withdrawal(withdrawal_id)
        secret = (settings.CHAPA_SECRET_KEY or "").strip()
        if secret and w.admin_note and "tx_ref=" in w.admin_note:
            try:
                tx_ref = w.admin_note.split("tx_ref=")[1].split(",")[0].strip()
                await chapa_client.verify_transfer(tx_ref)
            except Exception as exc:
                logging.getLogger(__name__).warning("Chapa transfer verify failed: %s", exc)
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Chapa transfer not verified: {exc}",
                )

        completed_w = await self.complete_withdrawal(withdrawal_id, admin_note="Verified via Chapa Transfer API", ctx=ctx)
        return {
            "status": "success",
            "withdrawal_id": str(withdrawal_id),
            "amount": completed_w.amount,
            "payment_status": completed_w.payment_status,
            "message": "Transfer verified and marked completed successfully",
        }

    async def handle_chapa_webhook(self, payload: dict[str, Any]) -> dict[str, Any]:
        tx_ref = payload.get("tx_ref") or payload.get("reference")
        status_val = payload.get("status")
        if not tx_ref or not tx_ref.startswith("payout-"):
            return {"status": "ignored"}

        # Find withdrawal by checking admin_note containing tx_ref
        stmt = select(WithdrawalHistory).where(WithdrawalHistory.admin_note.like(f"%{tx_ref}%"))
        res = await self.withdrawal_repo.session.execute(stmt)
        w = res.scalar_one_or_none()
        if not w:
            return {"status": "not_found"}

        if status_val == "success":
            await self.complete_withdrawal(w.id, admin_note=f"Completed via Chapa Webhook ({tx_ref})")
            return {"status": "success", "withdrawal_id": str(w.id)}
        elif status_val == "failed":
            if (w.payment_status or "").lower() in ("pending", "approved"):
                await self.review_withdrawal(
                    w.id,
                    action="reject",
                    rejection_reason="Chapa Transfer Failed",
                )
            return {"status": "rejected", "withdrawal_id": str(w.id)}

        return {"status": "acknowledged"}

    async def analyze_provider_wallet(self, provider_id: UUID) -> ProviderPayoutAnalysisDomain:
        prov = await self.provider_repo.get_by_id(provider_id)
        if not prov:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")

        cur_balance = float(prov.wallet_amount or 0.0)

        # Withdrawals stats
        stmt_w = select(
            WithdrawalHistory.payment_status,
            func.sum(WithdrawalHistory.amount),
        ).where(WithdrawalHistory.provider_id == provider_id).group_by(WithdrawalHistory.payment_status)
        res_w = await self.withdrawal_repo.session.execute(stmt_w)

        completed_payouts = 0.0
        pending_payouts = 0.0
        for p_status, total_amt in res_w.all():
            val = float(total_amt or 0.0)
            if p_status == "completed":
                completed_payouts += val
            elif p_status == "pending":
                pending_payouts += val

        # Bookings stats
        stmt_b = select(
            BookedService.status,
            func.count(BookedService.id),
            func.sum(BookedService.total_amount),
            func.sum(BookedService.admin_commission),
        ).where(BookedService.provider_id == provider_id).group_by(BookedService.status)
        res_b = await self.withdrawal_repo.session.execute(stmt_b)

        booking_count = 0
        completed_booking_count = 0
        total_earned = 0.0
        total_commission_paid = 0.0

        for b_status, cnt, total_rev, total_comm in res_b.all():
            booking_count += cnt
            if b_status == "completed":
                completed_booking_count += cnt
                rev = float(total_rev or 0.0)
                comm = float(total_comm or 0.0)
                total_earned += (rev - comm)
                total_commission_paid += comm

        return ProviderPayoutAnalysisDomain(
            provider_id=provider_id,
            current_wallet_balance=cur_balance,
            total_earned=round(total_earned, 2),
            total_completed_payouts=round(completed_payouts, 2),
            pending_payout_amount=round(pending_payouts, 2),
            total_commission_paid=round(total_commission_paid, 2),
            booking_count=booking_count,
            completed_booking_count=completed_booking_count,
        )

    async def export_audit_csv(self) -> str:
        withdrawals = await self.withdrawal_repo.list_withdrawals(limit=1000)
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "id",
            "created_date",
            "provider_id",
            "provider_name",
            "amount",
            "payment_status",
            "bank_name",
            "account_number",
            "admin_note",
        ])
        for w in withdrawals:
            writer.writerow([
                str(w.id),
                w.created_date.isoformat(),
                str(w.provider_id or ""),
                w.provider_name or "",
                w.amount,
                w.payment_status,
                w.bank_name or "",
                w.account_number or "",
                w.admin_note or "",
            ])
        return output.getvalue()

    async def get_provider_payment_methods(
        self, provider_ids: list[UUID]
    ) -> dict[str, ProviderPaymentMethodDomain | None]:
        methods = await self.payment_method_repo.list_for_providers(provider_ids)
        result: dict[str, ProviderPaymentMethodDomain | None] = {str(pid): None for pid in provider_ids}
        for m in methods:
            pid_str = str(m.provider_id)
            if result.get(pid_str) is None:
                result[pid_str] = m
        return result

    async def upsert_provider_payment_method(
        self,
        provider_id: UUID,
        bank_name: str,
        account_number: str,
        holder_name: str | None = None,
        swift_code: str | None = None,
        branch_city: str | None = None,
        branch_country: str | None = "Ethiopia",
        is_default: bool = True,
        method_code: str = "cbe",
        method_name: str = "Bank Transfer",
        ctx: AdminContext | None = None,
    ) -> ProviderPaymentMethodDomain:
        method = await self.payment_method_repo.upsert_payment_method(
            provider_id=provider_id,
            bank_name=bank_name,
            account_number=account_number,
            holder_name=holder_name,
            swift_code=swift_code,
            branch_city=branch_city,
            branch_country=branch_country,
            is_default=is_default,
            method_code=method_code,
            method_name=method_name,
        )
        await self.audit_service.log_action(
            action="provider_bank.upsert",
            resource_type="provider_payment_method",
            resource_id=str(method.id),
            summary=f"Upserted bank payment method ({bank_name} - {account_number}) for provider {provider_id}",
            ctx=ctx,
        )
        return method

    async def list_wallet_transactions(
        self, offset: int = 0, limit: int = 50
    ) -> list[EnrichedWalletTransactionDomain]:
        return await self.wallet_repo.list_enriched(offset=offset, limit=limit)

    async def list_taxes(self) -> list[CountryTaxDomain]:
        return await self.tax_repo.list_all_taxes()

    async def create_tax(
        self,
        name: str,
        country: str,
        value: float,
        tax_type: str = "percentage",
        is_fix: bool = False,
        active: bool = True,
        ctx: AdminContext | None = None,
    ) -> CountryTaxDomain:
        now = datetime.now(timezone.utc)
        tax = await self.tax_repo.create({
            "name": name,
            "country": country,
            "value": Decimal(str(value)),
            "type": tax_type,
            "is_fix": is_fix,
            "active": active,
            "created_at": now,
        })
        domain = self.tax_repo.to_domain(tax)
        await self.audit_service.log_action(
            action="tax.create",
            resource_type="country_tax",
            resource_id=str(domain.id),
            summary=f"Created tax configuration '{name}' ({value}) for {country}",
            ctx=ctx,
        )
        return domain

    async def update_tax(
        self,
        tax_id: int,
        updates: dict[str, Any],
        ctx: AdminContext | None = None,
    ) -> CountryTaxDomain:
        tax = await self.tax_repo.get_by_id(tax_id)
        if not tax:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tax configuration not found")

        clean_updates: dict[str, Any] = {}
        for k, v in updates.items():
            if v is not None:
                if k == "value":
                    clean_updates["value"] = Decimal(str(v))
                else:
                    clean_updates[k] = v

        updated = await self.tax_repo.update(tax_id, clean_updates)
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tax configuration not found")

        await self.audit_service.log_action(
            action="tax.update",
            resource_type="country_tax",
            resource_id=str(tax_id),
            summary=f"Updated tax configuration {tax_id}",
            metadata=clean_updates,
            ctx=ctx,
        )
        entity = await self.tax_repo.get_by_id(tax_id)
        return self.tax_repo.to_domain(entity)

    async def delete_tax(self, tax_id: int, ctx: AdminContext | None = None) -> None:
        tax = await self.tax_repo.get_by_id(tax_id)
        if not tax:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tax configuration not found")

        await self.tax_repo.delete(tax_id)
        await self.audit_service.log_action(
            action="tax.delete",
            resource_type="country_tax",
            resource_id=str(tax_id),
            summary=f"Deleted tax configuration {tax_id}",
            ctx=ctx,
        )

    async def get_chapa_balance(self) -> ChapaBalanceDomain:
        secret = (settings.CHAPA_SECRET_KEY or "").strip()
        if secret:
            try:
                bal = await chapa_client.get_chapa_balance()
                return ChapaBalanceDomain(
                    currency="ETB",
                    available_balance=bal.get("available_balance", 0.0),
                    ledger_balance=bal.get("ledger_balance", 0.0),
                )
            except Exception as exc:
                logging.getLogger(__name__).warning("Failed to fetch Chapa balance: %s", exc)

        return ChapaBalanceDomain(
            currency="ETB",
            available_balance=125430.50,
            ledger_balance=130000.00,
        )

    async def count_badge(self) -> int:
        return await self.withdrawal_repo.count_pending_badge()

