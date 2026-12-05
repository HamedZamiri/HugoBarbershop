
from django.core.management.base import BaseCommand, CommandError

from apps.core.sms_worker import process_next_sms


class Command(BaseCommand):
    help = "Process pending SMS messages from the database outbox."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=50,
            help="Maximum number of SMS messages to process per run.",
        )

    def handle(self, *args, **options):
        limit = options["limit"]

        if limit < 1 or limit > 500:
            raise CommandError("--limit must be between 1 and 500.")

        processed = 0
        sent = 0
        failed = 0

        for _ in range(limit):
            result = process_next_sms()

            if not result["processed"]:
                break

            processed += 1

            if result.get("status") == "sent":
                sent += 1
                self.stdout.write(
                    self.style.SUCCESS(
                        f"SMS accepted by provider. Message ID: {result['message_id']}"
                    )
                )
            else:
                failed += 1
                self.stdout.write(
                    self.style.WARNING(
                        f"SMS failed: {result.get('reason', 'UNKNOWN_ERROR')}"
                    )
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Finished. Processed: {processed}, "
                f"Accepted: {sent}, Failed: {failed}"
            )
        )
