"""Start a clean SecureDT demonstration session.

Sets the dashboard clean-session epoch to now. Dashboard counts and history
pages then start empty and only include records created after this moment.

Retained untouched: Django users/administrators, storage destination and
resource registrations, MEC agents, security audit records, database rows,
and every actual dataset file in Local/MEC/Cloud storage folders. No tables
are dropped and no files are deleted. Removing the DashboardEpoch row
restores the full historical view.
"""

from django.core.management.base import BaseCommand

from datasets.models import reset_dashboard_epoch


class Command(BaseCommand):
    help = "Reset dashboard counts/history to a clean session (retains all records and files)."

    def handle(self, *args, **options):
        epoch = reset_dashboard_epoch()
        self.stdout.write(
            self.style.SUCCESS(
                f"Clean session started at {epoch.reset_at.isoformat()}. "
                "Dashboard counts and history are now empty; existing records and stored files were retained."
            )
        )
