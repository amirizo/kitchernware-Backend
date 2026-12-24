from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.whatsapp import kliqo
from apps.whatsapp.reports import send_due, update_statuses
from apps.whatsapp.templates import TEMPLATES, as_markdown


class Command(BaseCommand):
    help = 'Send the WhatsApp reports that are due. Run every hour. --check only looks whether Kliqo is ready.'

    def add_arguments(self, parser):
        parser.add_argument('--check', action='store_true')
        parser.add_argument('--templates', metavar='SITE', help='Write docs/whatsapp-templates.md, with buttons to this website')

    def handle(self, *args, check=False, templates=None, **options):
        if templates:
            Path('docs/whatsapp-templates.md').write_text(as_markdown(templates), encoding='utf-8')
            return
        if check:
            return self.check_ready()
        self.stdout.write(f'Sent: {send_due()}')
        update_statuses()

    def check_ready(self):
        if not kliqo.connected():
            self.stdout.write('KLIQO_API_KEY and KLIQO_PHONE_NUMBER_ID are not both set.')
            return
        try:
            numbers = kliqo.call('GET', '/phone_numbers')['results']
            mine = [n for n in numbers if str(n['phone_number_id']) == settings.KLIQO_PHONE_NUMBER_ID]
            self.stdout.write(f"Number: {mine[0]['status'] if mine else 'not found with this key'}")
            found, page = {}, 1
            while True:
                res = kliqo.call('GET', f'/templates?page={page}')
                found.update({t['name']: (t['status'], t['language']) for t in res['results']})
                if not res.get('next'):
                    break
                page += 1
            for report, language in TEMPLATES:
                name = f'shop_{report}_{language}'
                status, its_language = found.get(name, ('missing', language))
                self.stdout.write(f'{name}: {status}' + ('' if its_language == language else f', but in {its_language}'))
        except kliqo.KliqoError as exc:
            self.stdout.write(f'Kliqo answered: {exc.code}')
