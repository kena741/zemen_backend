"""Gated money writers. Routers must refuse unless PAYMENTS_WRITES_ENABLED.

Never trust amount, user id, or role from the client for credits/debits.
Chapa amount and booking columns are the source of truth.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security.deps import AuthContext
from app.core.services import booking_service, chapa_client, commission, ledger
from app.core.services.chapa_client import ChapaHttp
from app.persistence.repositories.customer_repo import CustomerRepository
from app.persistence.repositories.payment_repo import PaymentRepository
from app.persistence.repositories.wallet_transaction_repo import WalletTransactionRepository
from app.persistence.repositories.provider_repo import ProviderRepository
from app.persistence.sqlalchemy.models import (
    BookedService,
    Customer,
    Payment,
    Provider,
    ProviderPaymentMethod,
    WithdrawalHistory,
)

REFUNDABLE = frozenset({"pending", "accepted", "rejected"})
COMPLETABLE = frozenset({"accepted", "on_the_way", "in_progress", "hold", "pending_approval", "pending_extra_payment"})


def _owns_customer(booking: BookedService, ctx: AuthContext) -> bool:
    return ctx.customer_id is not None and booking.customer_id == ctx.customer_id


def _owns_provider(booking: BookedService, ctx: AuthContext) -> bool:
    return ctx.provider_id is not None and booking.provider_id == ctx.provider_id


def _short(booking_id: UUID) -> str:
    return str(booking_id).replace("-", "")[:6]


def refund_note(booking_id: UUID) -> str:
    return f"Order #{_short(booking_id)} cancel refund"


def payout_note(booking_id: UUID) -> str:
    return f"Order #{_short(booking_id)} completed (payout after admin commission)"


async def _payment_for_ref(db: AsyncSession, tx_ref: str) -> Payment | None:
    return (
        await db.execute(select(Payment).where(Payment.provider_ref == tx_ref).limit(1))
    ).scalar_one_or_none()


async def verify_and_apply(
    db: AsyncSession,
    *,
    ctx: AuthContext,
    tx_ref: str,
    purpose: str,
    booking_id: UUID | None = None,
    http: ChapaHttp | None = None,
) -> dict:
    purpose = (purpose or "").strip().lower()
    if purpose not in {"wallet", "booking", "activation", "tier", "featured", "job"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid purpose")
    chapa = await chapa_client.verify_tx_ref(tx_ref, http=http)
    existing_pay = await _payment_for_ref(db, chapa.tx_ref)

    if purpose == "wallet":
        if existing_pay is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="tx_ref already used")
        if ctx.customer_id is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer profile required")
        customer = (
            await db.execute(select(Customer).where(Customer.id == ctx.customer_id))
        ).scalar_one_or_none()
        if customer is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
        row, created = await ledger.apply_ledger(
            db,
            kind="customer",
            owner_id=customer.id,
            user_id=customer.user_id or ctx.user_id,
            amount=chapa.amount,
            is_credit=True,
            note="Wallet top-up",
            transaction_id=chapa.tx_ref,
            payment_type="chapa",
        )
        return {
            "purpose": purpose,
            "tx_ref": chapa.tx_ref,
            "amount": str(chapa.amount),
            "created": created,
            "id": str(row.id),
        }

    if purpose == "booking":
        if booking_id is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="bookingId is required")
        booking = await booking_service.get_booking(db, booking_id)
        if booking is None or not _owns_customer(booking, ctx):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
        expected = commission.booking_gross(booking)
        if expected > 0 and chapa.amount + Decimal("0.01") < expected:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Paid amount is less than booking total")
        if existing_pay is not None and existing_pay.booking_id != booking.id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="tx_ref already used")
        booking.payment_completed = True
        booking.payment_status = "payment_completed"
        booking.payment_type = booking.payment_type or "chapa"
        booking.next_cycle_due = False
        if existing_pay is None:
            db.add(
                Payment(
                    id=uuid4(),
                    booking_id=booking.id,
                    customer_id=booking.customer_id or ctx.customer_id or ctx.user_id,
                    amount=chapa.amount,
                    currency=chapa.currency,
                    status="payment_completed",
                    payment_method="chapa",
                    provider="chapa",
                    provider_ref=chapa.tx_ref,
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
            )
        await db.flush()
        return {
            "purpose": purpose,
            "tx_ref": chapa.tx_ref,
            "booking_id": str(booking.id),
            "amount": str(chapa.amount),
        }

    if purpose == "activation":
        if ctx.provider_id is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Provider profile required")
        provider = (
            await db.execute(select(Provider).where(Provider.id == ctx.provider_id).with_for_update())
        ).scalar_one_or_none()
        if provider is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
        if provider.activation_tx_ref and provider.activation_tx_ref != chapa.tx_ref:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Activation already paid")
        provider.activation_paid = True
        provider.activation_paid_at = provider.activation_paid_at or datetime.now(UTC)
        provider.activation_tx_ref = chapa.tx_ref
        await db.flush()
        return {"purpose": purpose, "tx_ref": chapa.tx_ref, "provider_id": str(provider.id)}

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"{purpose} verification is scaffolded; Edge remains the writer",
    )


async def complete_booking_payout(db: AsyncSession, *, ctx: AuthContext, booking_id: UUID) -> dict:
    booking = await booking_service.get_booking(db, booking_id)
    if booking is None or not _owns_provider(booking, ctx):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    current = (booking.status or "").lower()
    note = payout_note(booking.id)
    existing = await ledger.find_existing(
        db, transaction_id=str(booking.id), kind="provider", note=note, is_credit=True
    )
    if current == "completed" and existing is not None:
        return {"booking_id": str(booking.id), "status": "completed", "created": False, "amount": existing.amount}
    if current not in COMPLETABLE and current != "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot complete booking in status '{booking.status}'",
        )
    gross = commission.booking_gross(booking)
    rule = await commission.admin_commission_rule(db)
    payout = commission.provider_net(gross, booking_commission=booking.admin_commission, rule=rule)
    if payout <= 0:
        booking.status = "completed"
        await db.flush()
        return {"booking_id": str(booking.id), "status": "completed", "created": False, "amount": "0"}
    prov = await ProviderRepository(db).get_by_id(booking.provider_id)
    row, created = await ledger.apply_ledger(
        db,
        kind="provider",
        owner_id=booking.provider_id,
        user_id=prov.user_id if prov else None,
        amount=payout,
        is_credit=True,
        note=note,
        transaction_id=str(booking.id),
        payment_type=booking.payment_type or "wallet",
    )
    booking.status = "completed"
    await db.flush()
    return {"booking_id": str(booking.id), "status": "completed", "created": created, "amount": row.amount}


async def refund_booking(db: AsyncSession, *, ctx: AuthContext, booking_id: UUID) -> dict:
    booking = await booking_service.get_booking(db, booking_id)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if not (_owns_customer(booking, ctx) or _owns_provider(booking, ctx)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    current = (booking.status or "").lower()
    if current not in REFUNDABLE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot refund booking in status '{booking.status}'",
        )
    if booking.payment_completed is not True:
        return {"booking_id": str(booking.id), "created": False, "amount": "0", "reason": "unpaid"}
    customer_id = booking.customer_id
    if customer_id is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking has no customer")
    pay = (
        await db.execute(
            select(Payment)
            .where(Payment.booking_id == booking.id, Payment.status == "payment_completed")
            .order_by(Payment.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    amount = Decimal(pay.amount) if pay is not None and pay.amount else commission.booking_gross(booking)
    if amount <= 0:
        return {"booking_id": str(booking.id), "created": False, "amount": "0", "reason": "zero"}
    note = refund_note(booking.id)
    cust = await CustomerRepository(db).get_by_id(customer_id)
    row, created = await ledger.apply_ledger(
        db,
        kind="customer",
        owner_id=customer_id,
        user_id=cust.user_id if cust else None,
        amount=amount,
        is_credit=True,
        note=note,
        transaction_id=str(booking.id),
        payment_type=booking.payment_type or "chapa",
    )
    return {"booking_id": str(booking.id), "created": created, "amount": row.amount}


async def request_withdrawal(
    db: AsyncSession,
    *,
    ctx: AuthContext,
    amount: Decimal,
    payment_method_id: UUID | None,
    note: str | None,
) -> WithdrawalHistory:
    if ctx.provider_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Provider profile required")
    if amount <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Amount must be greater than 0")
    provider = (
        await db.execute(select(Provider).where(Provider.id == ctx.provider_id).with_for_update())
    ).scalar_one_or_none()
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found")
    balance = ledger.parse_money(provider.wallet_amount)
    if amount > balance:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Amount exceeds wallet balance")
    method = None
    if payment_method_id is not None:
        method = (
            await db.execute(
                select(ProviderPaymentMethod).where(
                    ProviderPaymentMethod.id == payment_method_id,
                    ProviderPaymentMethod.provider_id == ctx.provider_id,
                )
            )
        ).scalar_one_or_none()
        if method is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Payment method not found")
    now = datetime.now(UTC)
    row = WithdrawalHistory(
        id=uuid4(),
        amount=ledger.format_provider_wallet(amount),
        created_date=now,
        note=note,
        payment_status="pending",
        provider_id=ctx.provider_id,
        payment_method_id=str(payment_method_id) if payment_method_id else None,
        holder_name=method.holder_name if method else None,
        bank_name=method.bank_name if method else None,
        account_number=method.account_number if method else None,
        swift_code=method.swift_code if method else None,
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    return row


SERVICE_FEE_NOTE = "Service fee debited"
WALLET_TOPUP_NOTE = "Wallet top-up"


async def credit_wallet_topup(
    db: AsyncSession,
    *,
    user_id: UUID,
    tx_ref: str,
    amount: Decimal,
    account_type: str = "customer",
    payment_type: str = "telebirr",
) -> dict:
    """Idempotent wallet credit for a confirmed gateway top-up (tx_ref as transaction id)."""
    kind = (account_type or "customer").strip().lower()
    if kind not in {"customer", "provider"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid accountType")
    tx_clean = (tx_ref or "").strip()
    if not tx_clean:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="tx_ref is required")
    if amount <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Amount must be greater than 0")

    if kind == "customer":
        customer = await CustomerRepository(db).get_by_user_id(user_id)
        if customer is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer profile required")
        owner_id = customer.id
    else:
        provider = await ProviderRepository(db).get_by_user_id(user_id)
        if provider is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Provider profile required")
        owner_id = provider.id

    row, created = await ledger.apply_ledger(
        db,
        kind=kind,
        owner_id=owner_id,
        user_id=user_id,
        amount=amount,
        is_credit=True,
        note=WALLET_TOPUP_NOTE,
        transaction_id=tx_clean,
        payment_type=payment_type,
    )
    await db.flush()
    return {
        "status": "success",
        "purpose": "wallet",
        "tx_ref": tx_clean,
        "amount": row.amount,
        "created": created,
        "id": str(row.id),
        "accountType": kind,
    }


async def pay_booking_with_wallet(
    db: AsyncSession,
    *,
    ctx: AuthContext,
    booking_id: UUID,
    extra_payment: bool = False,
    remaining_balance: bool = False,
    full_obligation: Decimal | None = None,
) -> dict:
    """Debit customer wallet for an unpaid booking owned by the caller."""
    booking = await booking_service.get_booking(db, booking_id)
    if booking is None or not _owns_customer(booking, ctx):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

    customer_id = booking.customer_id or ctx.customer_id
    if customer_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

    customer_repo = CustomerRepository(db)
    customer = await customer_repo.get_by_id(customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

    if booking.payment_completed is True and not extra_payment and not remaining_balance:
        return {
            "ok": True,
            "bookingId": str(booking.id),
            "newBalance": float(ledger.parse_money(customer.wallet_amount)),
            "amount": "0",
            "created": False,
        }

    amount = commission.booking_gross(booking)
    if remaining_balance and full_obligation is not None and full_obligation > 0:
        paid = ledger.parse_money(booking.total_amount)
        amount = max(full_obligation - paid, Decimal("0"))
    if extra_payment:
        extra = ledger.parse_money(booking.extra_charge_amount)
        if extra > 0:
            amount = extra

    balance = ledger.parse_money(customer.wallet_amount)
    if amount > 0 and amount > balance:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Wallet amount insufficient.",
        )

    created = False
    if amount > 0:
        _row, created = await ledger.apply_ledger(
            db,
            kind="customer",
            owner_id=customer_id,
            user_id=ctx.user_id,
            amount=amount,
            is_credit=False,
            note=SERVICE_FEE_NOTE,
            transaction_id=str(booking.id),
            payment_type="wallet",
        )

    booking.payment_completed = True
    booking.payment_status = "payment_completed"
    booking.payment_type = "wallet"
    booking.next_cycle_due = False
    if extra_payment:
        booking.status = "pending_approval"
    elif remaining_balance and full_obligation is not None and full_obligation > 0:
        booking.total_amount = full_obligation
    else:
        booking.total_amount = amount if amount > 0 else booking.total_amount

    await db.flush()
    customer = await customer_repo.get_by_id(customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

    return {
        "ok": True,
        "bookingId": str(booking.id),
        "newBalance": float(ledger.parse_money(customer.wallet_amount)),
        "amount": ledger.format_provider_wallet(amount),
        "created": created,
    }


async def finalize_booking_telebirr_payment(
    db: AsyncSession,
    *,
    ctx: AuthContext,
    booking_id: UUID,
    tx_ref: str,
    amount: Decimal,
    remaining_balance: bool = False,
    extra_payment: bool = False,
) -> dict:
    """Mark booking paid after Telebirr queryOrder success (parity with web telebirrServer)."""
    booking = await booking_service.get_booking(db, booking_id)
    if booking is None or not _owns_customer(booking, ctx):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")

    is_top_up = remaining_balance or extra_payment
    if booking.payment_completed is True and not is_top_up:
        return {
            "status": "success",
            "purpose": "booking",
            "tx_ref": tx_ref,
            "booking_id": str(booking.id),
            "amount": str(amount),
            "created": False,
        }

    customer_id = booking.customer_id or ctx.customer_id
    paid_amount = amount if amount > 0 else Decimal("0")
    created = False
    wallet_tx_repo = WalletTransactionRepository(db)
    payment_repo = PaymentRepository(db)

    if customer_id is not None and paid_amount > 0:
        if remaining_balance:
            note = f"Remaining balance via Telebirr:{tx_ref}"
        elif extra_payment:
            note = f"Extra charge via Telebirr:{tx_ref}"
        else:
            note = "Service fee paid via Telebirr"

        existing_note = await ledger.find_existing(
            db,
            transaction_id=str(booking.id),
            kind="customer",
            note=note,
            is_credit=False,
        )
        should_insert = existing_note is None
        if should_insert and not is_top_up:
            prior = await wallet_tx_repo.find_customer_debit(
                transaction_id=str(booking.id),
                payment_type="telebirr",
            )
            if prior is not None:
                should_insert = False

        if should_insert:
            _row, created = await ledger.apply_ledger(
                db,
                kind="customer",
                owner_id=customer_id,
                user_id=ctx.user_id,
                amount=paid_amount,
                is_credit=False,
                note=note,
                transaction_id=str(booking.id),
                payment_type="telebirr",
            )

    booking.payment_completed = True
    booking.payment_status = "payment_completed"
    booking.payment_type = "telebirr"
    booking.next_cycle_due = False
    if extra_payment:
        booking.status = "pending_approval"
    elif remaining_balance:
        full = max(
            Decimal("0"),
            ledger.parse_money(booking.sub_total)
            if getattr(booking, "sub_total", None) is not None
            else ledger.parse_money(booking.total_amount),
        )
        if full <= 0:
            full = paid_amount
        booking.total_amount = full
    else:
        booking.total_amount = paid_amount

    existing_pay = await payment_repo.get_by_provider_ref(tx_ref)
    if existing_pay is None:
        pay_customer_id = booking.customer_id or ctx.customer_id or ctx.user_id
        await payment_repo.create_completed(
            booking_id=booking.id,
            customer_id=pay_customer_id,
            amount=paid_amount,
            provider_ref=tx_ref,
            payment_method="telebirr",
            provider="telebirr",
        )

    await db.flush()
    return {
        "status": "success",
        "purpose": "booking",
        "tx_ref": tx_ref,
        "booking_id": str(booking.id),
        "amount": str(paid_amount),
        "created": created,
    }


async def create_booking_with_wallet(
    db: AsyncSession,
    *,
    ctx: AuthContext,
    create_booking,
    payload: dict,
) -> dict:
    """Atomic Initial Payment: create Booking then wallet debit; rollback on failure leaves no unpaid row."""
    if ctx.customer_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer profile required")
    data = dict(payload)
    data["payment_completed"] = False
    data["payment_status"] = "pending_payment"
    data["payment_type"] = "wallet"
    created = await create_booking(data)
    booking_id = created.id if hasattr(created, "id") else created.get("id")
    return await pay_booking_with_wallet(db, ctx=ctx, booking_id=booking_id)


async def create_booking_from_gateway_payment(
    db: AsyncSession,
    *,
    ctx: AuthContext,
    tx_ref: str,
    amount: Decimal,
    gateway: str,
    create_booking,
    payload: dict,
) -> dict:
    """Idempotent Initial Payment: paid gateway tx_ref → at most one Booking."""
    if ctx.customer_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer profile required")
    ref = (tx_ref or "").strip()
    if not ref:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="tx_ref is required")
    payment_repo = PaymentRepository(db)
    existing = await payment_repo.get_by_provider_ref(ref)
    if existing is not None and existing.booking_id is not None:
        return {
            "ok": True,
            "bookingId": str(existing.booking_id),
            "tx_ref": ref,
            "created": False,
        }
    method = "chapa" if gateway == "chapa" else "telebirr"
    data = dict(payload)
    data["payment_completed"] = True
    data["payment_status"] = "payment_completed"
    data["payment_type"] = method
    if amount > 0:
        data["total_amount"] = amount
    created = await create_booking(data)
    booking_id = created.id if hasattr(created, "id") else created.get("id")
    await payment_repo.create_completed(
        booking_id=booking_id,
        customer_id=ctx.customer_id,
        amount=amount if amount > 0 else Decimal("0"),
        provider_ref=ref,
        payment_method=method,
        provider=method,
    )
    await db.flush()
    return {
        "ok": True,
        "bookingId": str(booking_id),
        "tx_ref": ref,
        "created": True,
    }


async def cancel_pending_withdrawal(db: AsyncSession, *, ctx: AuthContext, withdrawal_id: UUID) -> WithdrawalHistory:
    if ctx.provider_id is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Provider profile required")
    row = (
        await db.execute(
            select(WithdrawalHistory).where(
                WithdrawalHistory.id == withdrawal_id,
                WithdrawalHistory.provider_id == ctx.provider_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Withdrawal not found")
    if (row.payment_status or "").lower() not in {"pending"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only pending withdrawals can be cancelled")
    row.payment_status = "cancelled"
    await db.flush()
    await db.refresh(row)
    return row
