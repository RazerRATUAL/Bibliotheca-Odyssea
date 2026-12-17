from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.importer.services import ExcelImportService


class Command(BaseCommand):
    help = "Importă catalogul de cărți dintr-un fișier .xls sau .xlsx."

    def add_arguments(self, parser):
        parser.add_argument("path", type=str, help="Calea către fișierul .xls sau .xlsx.")
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Simulează importul fără a salva modificări în baza de date.",
        )

    def handle(self, *args, **options):
        file_path = Path(options["path"])
        if not file_path.exists() or not file_path.is_file():
            raise CommandError(f"Fișierul nu există: {file_path}")

        dry_run = options["dry_run"]
        summary = ExcelImportService.import_workbook(file_path, dry_run=dry_run, actor=None)

        mode_label = "DRY-RUN (nesalvat)" if dry_run else "IMPORT CONFIRMAT"
        self.stdout.write(self.style.SUCCESS(f"=== {mode_label} ==="))
        self.stdout.write(f"Camere procesate: {summary['rooms_count']}")
        self.stdout.write(f"Rafturi noi: {summary['shelves_created']}")
        self.stdout.write(f"Cărți create: {summary['books_created']}")
        self.stdout.write(f"Cărți actualizate: {summary['books_updated']}")
        self.stdout.write(f"Rânduri sărite: {summary['books_skipped']}")
        self.stdout.write(f"Cărți cu note împrumut vechi: {summary['legacy_unavailable_count']}")
        if summary["warnings"]:
            self.stdout.write(self.style.WARNING(f"Avertismente ({len(summary['warnings'])}):"))
            for warning in summary["warnings"]:
                self.stdout.write(f"  - {warning}")
