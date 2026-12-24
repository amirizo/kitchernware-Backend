"""
The wording of the reports. WhatsApp only lets a business start a conversation with a message it
has approved, so each of these must exist in Kliqo, word for word, as shop_<report>_<language>
(category: utility). Changing one here means sending the new wording for approval first.
docs/whatsapp-templates.md lists them ready to copy; `send_whatsapp_reports --templates` writes it.

Meta's own library of ready templates has none for sales or stock, only orders and payments.

The language is in the name because Kliqo finds a business's template by name alone.
WhatsApp allows no line breaks inside a value, and no value at the very start or end of the body.
"""
import re

FOOTER = {'en': 'Change your reports in the shop system', 'sw': 'Badilisha ripoti zako kwenye mfumo wa duka'}
# (title, body, button, the page the button opens)
TEMPLATES = {
    ('sales', 'en'): (
        'Sales report',
        'Here are the numbers for *{{1}}*, {{2}}.\n\n'
        'Sales: *{{3}}*\nNumber of sales: {{4}}\nCost of goods: {{5}}\nExpenses: {{6}}\nProfit: *{{7}}*\n\n'
        'Open the report to see every detail.', 'Open report', 'reports'),
    ('sales', 'sw'): (
        'Ripoti ya mauzo',
        'Haya ndiyo mauzo ya *{{1}}*, {{2}}.\n\n'
        'Mauzo: *{{3}}*\nIdadi ya mauzo: {{4}}\nGharama za bidhaa: {{5}}\nMatumizi: {{6}}\nFaida: *{{7}}*\n\n'
        'Fungua ripoti kuona maelezo yote.', 'Fungua ripoti', 'reports'),
    ('best_sellers', 'en'): (
        'Best sellers',
        'These products sold the most at *{{1}}*, {{2}}.\n\n{{3}}\n\nOpen the report to see the rest.',
        'Open report', 'reports'),
    ('best_sellers', 'sw'): (
        'Bidhaa zilizouzwa zaidi',
        'Bidhaa hizi zimeuzwa zaidi *{{1}}*, {{2}}.\n\n{{3}}\n\nFungua ripoti kuona nyingine.',
        'Fungua ripoti', 'reports'),
    ('low_stock', 'en'): (
        'Low stock',
        'It is time to restock at *{{1}}*, {{2}}.\n\nProducts running low: *{{3}}*\n{{4}}\n\n'
        'Open your inventory to see them all.', 'Open inventory', 'inventory'),
    ('low_stock', 'sw'): (
        'Bidhaa zinakaribia kuisha',
        'Ni wakati wa kuongeza bidhaa *{{1}}*, {{2}}.\n\nBidhaa zinazokaribia kuisha: *{{3}}*\n{{4}}\n\n'
        'Fungua stoo kuziona zote.', 'Fungua stoo', 'inventory'),
}

# WhatsApp wants an example of every value when a template is sent for approval
EXAMPLES = {
    ('sales', 'en'): ['Zawadi Store', '24 December 2026', 'TSh 850,000', '14', 'TSh 560,000', 'TSh 45,000', 'TSh 245,000'],
    ('sales', 'sw'): ['Zawadi Store', '24 Desemba 2026', 'TSh 850,000', '14', 'TSh 560,000', 'TSh 45,000', 'TSh 245,000'],
    ('best_sellers', 'en'): ['Zawadi Store', '21 to 27 December 2026', '1. Running shoes, 12 sold; 2. Desk lamp, 8 sold'],
    ('best_sellers', 'sw'): ['Zawadi Store', '21 hadi 27 Desemba 2026', '1. Running shoes, 12; 2. Desk lamp, 8'],
    ('low_stock', 'en'): ['Zawadi Store', '24 December 2026', '2', 'Rose gold watch (none left), Sling bag (4 left)'],
    ('low_stock', 'sw'): ['Zawadi Store', '24 Desemba 2026', '2', 'Rose gold watch (zimeisha), Sling bag (zimebaki 4)'],
}


def variables(body):
    return max(int(n) for n in re.findall(r'{{(\d+)}}', body))


def fill(body, values):
    return re.sub(r'{{(\d+)}}', lambda m: values[int(m[1]) - 1], body)


def render(report, language, values):
    title, body, *_ = TEMPLATES[report, language]
    return f'{title}\n\n{fill(body, values)}\n\n{FOOTER[language]}'


def as_markdown(site):
    """Everything to type into Kliqo's Templates page."""
    out = ['# WhatsApp templates to add in Kliqo', '',
           'Add these six under Templates, exactly as written, then submit them for approval.',
           'Written by `manage.py send_whatsapp_reports --templates` from `apps/whatsapp/templates.py`: change them there.', '']
    for (report, language), (title, body, button, page) in TEMPLATES.items():
        out += [f'## shop_{report}_{language}', '',
                f"- Language: {'English' if language == 'en' else 'Swahili'} (`{language}`)", '- Category: Utility',
                f'- Header: {title}', f'- Footer: {FOOTER[language]}',
                f'- Button (visit website): {button}, {site.rstrip("/")}/?page={page}', '',
                'Body:', '', '```', body, '```', '', 'Example values:', '',
                *(f'{i}. {v}' for i, v in enumerate(EXAMPLES[report, language], 1)), '']
    return '\n'.join(out)
