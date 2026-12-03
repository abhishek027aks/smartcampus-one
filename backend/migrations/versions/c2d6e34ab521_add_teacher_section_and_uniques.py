"""add teacher section assignments and tenant uniqueness

Revision ID: c2d6e34ab521
Revises: b1f5c921d7aa
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c2d6e34ab521"
down_revision: Union[str, Sequence[str], None] = "b1f5c921d7aa"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "teacher_sections",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("teacher_id", sa.Integer(), nullable=False),
        sa.Column("section_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["teacher_id"], ["teachers.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["section_id"], ["sections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("teacher_id", "section_id", name="uq_teacher_sections_teacher_section"),
    )
    op.create_index("ix_teacher_sections_teacher_id", "teacher_sections", ["teacher_id"])
    op.create_index("ix_teacher_sections_section_id", "teacher_sections", ["section_id"])
    op.create_unique_constraint("uq_teacher_subjects_teacher_subject", "teacher_subjects", ["teacher_id", "subject_id"])
    op.create_unique_constraint("uq_departments_college_code", "departments", ["college_id", "code"])
    op.create_unique_constraint("uq_courses_college_code", "courses", ["college_id", "code"])
    op.create_unique_constraint("uq_subjects_college_code", "subjects", ["college_id", "code"])
    op.create_unique_constraint("uq_rooms_college_number", "rooms", ["college_id", "room_number"])


def downgrade() -> None:
    op.drop_constraint("uq_rooms_college_number", "rooms", type_="unique")
    op.drop_constraint("uq_subjects_college_code", "subjects", type_="unique")
    op.drop_constraint("uq_courses_college_code", "courses", type_="unique")
    op.drop_constraint("uq_departments_college_code", "departments", type_="unique")
    op.drop_constraint("uq_teacher_subjects_teacher_subject", "teacher_subjects", type_="unique")
    op.drop_index("ix_teacher_sections_section_id", table_name="teacher_sections")
    op.drop_index("ix_teacher_sections_teacher_id", table_name="teacher_sections")
    op.drop_table("teacher_sections")
