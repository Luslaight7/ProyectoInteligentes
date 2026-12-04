"""Conserva los FID y permite un token FCM de compatibilidad."""

import sqlalchemy as sa
from alembic import op

revision = "0021_android_target"
down_revision = "0020_android_delivery"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("notification_android_devices", "installation_id",
                    existing_type=sa.String(128), type_=sa.String(512))
    op.add_column("notification_android_devices",
                  sa.Column("target_type", sa.String(5), nullable=False, server_default="fid"))
    op.create_check_constraint(op.f("ck_notification_android_devices_target_type_valid"),
                               "notification_android_devices", "target_type IN ('fid','token')")


def downgrade():
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS (SELECT 1 FROM notification_android_devices WHERE target_type = 'token')"
    )):
        raise RuntimeError("Existen registros de Android que requieren compatibilidad con token")
    op.drop_constraint(op.f("ck_notification_android_devices_target_type_valid"),
                       "notification_android_devices", type_="check")
    op.drop_column("notification_android_devices", "target_type")
    op.alter_column("notification_android_devices", "installation_id",
                    existing_type=sa.String(512), type_=sa.String(128))
