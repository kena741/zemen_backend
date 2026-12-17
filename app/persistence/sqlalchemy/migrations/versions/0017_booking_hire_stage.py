"""Add hire pipeline fields to booked_service.

Revision ID: 0017_booking_hire_stage
Revises: 0016_provider_doc_workflows
Create Date: 2026-12-17 12:30:00.000000
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0017_booking_hire_stage"
down_revision: Union[str, Sequence[str], None] = "0016_provider_doc_workflows"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        alter table public.booked_service
          add column if not exists hire_stage text,
          add column if not exists testing_started_at timestamptz,
          add column if not exists testing_ends_at timestamptz,
          add column if not exists hire_cancelled_from text,
          add column if not exists needs_discussion boolean not null default false
        """
    )
    op.execute(
        """
        do $$
        begin
          if not exists (
            select 1 from pg_constraint where conname = 'booked_service_hire_stage_check'
          ) then
            alter table public.booked_service
              add constraint booked_service_hire_stage_check
              check (
                hire_stage is null
                or hire_stage in ('upcoming', 'testing', 'hired', 'cancelled')
              );
          end if;
        end $$
        """
    )
    op.execute(
        """
        create index if not exists booked_service_hire_stage_idx
          on public.booked_service (hire_stage)
          where is_archived is not true
        """
    )


def downgrade() -> None:
    op.execute("drop index if exists booked_service_hire_stage_idx")
    op.execute(
        "alter table public.booked_service drop constraint if exists booked_service_hire_stage_check"
    )
    op.execute(
        """
        alter table public.booked_service
          drop column if exists hire_stage,
          drop column if exists testing_started_at,
          drop column if exists testing_ends_at,
          drop column if exists hire_cancelled_from,
          drop column if exists needs_discussion
        """
    )
