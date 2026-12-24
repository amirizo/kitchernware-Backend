# WhatsApp templates to add in Kliqo

Add these six under Templates, exactly as written, then submit them for approval.
Written by `manage.py send_whatsapp_reports --templates` from `apps/whatsapp/templates.py`: change them there.

## shop_sales_en

- Language: English (`en`)
- Category: Utility
- Header: Sales report
- Footer: Change your reports in the shop system
- Button (visit website): Open report, https://kitchenware.mpendaemall.com/?page=reports

Body:

```
Here are the numbers for *{{1}}*, {{2}}.

Sales: *{{3}}*
Number of sales: {{4}}
Cost of goods: {{5}}
Expenses: {{6}}
Profit: *{{7}}*

Open the report to see every detail.
```

Example values:

1. Zawadi Store
2. 24 December 2026
3. TSh 850,000
4. 14
5. TSh 560,000
6. TSh 45,000
7. TSh 245,000

## shop_sales_sw

- Language: Swahili (`sw`)
- Category: Utility
- Header: Ripoti ya mauzo
- Footer: Badilisha ripoti zako kwenye mfumo wa duka
- Button (visit website): Fungua ripoti, https://kitchenware.mpendaemall.com/?page=reports

Body:

```
Haya ndiyo mauzo ya *{{1}}*, {{2}}.

Mauzo: *{{3}}*
Idadi ya mauzo: {{4}}
Gharama za bidhaa: {{5}}
Matumizi: {{6}}
Faida: *{{7}}*

Fungua ripoti kuona maelezo yote.
```

Example values:

1. Zawadi Store
2. 24 Desemba 2026
3. TSh 850,000
4. 14
5. TSh 560,000
6. TSh 45,000
7. TSh 245,000

## shop_best_sellers_en

- Language: English (`en`)
- Category: Utility
- Header: Best sellers
- Footer: Change your reports in the shop system
- Button (visit website): Open report, https://kitchenware.mpendaemall.com/?page=reports

Body:

```
These products sold the most at *{{1}}*, {{2}}.

{{3}}

Open the report to see the rest.
```

Example values:

1. Zawadi Store
2. 21 to 27 December 2026
3. 1. Running shoes, 12 sold; 2. Desk lamp, 8 sold

## shop_best_sellers_sw

- Language: Swahili (`sw`)
- Category: Utility
- Header: Bidhaa zilizouzwa zaidi
- Footer: Badilisha ripoti zako kwenye mfumo wa duka
- Button (visit website): Fungua ripoti, https://kitchenware.mpendaemall.com/?page=reports

Body:

```
Bidhaa hizi zimeuzwa zaidi *{{1}}*, {{2}}.

{{3}}

Fungua ripoti kuona nyingine.
```

Example values:

1. Zawadi Store
2. 21 hadi 27 Desemba 2026
3. 1. Running shoes, 12; 2. Desk lamp, 8

## shop_low_stock_en

- Language: English (`en`)
- Category: Utility
- Header: Low stock
- Footer: Change your reports in the shop system
- Button (visit website): Open inventory, https://kitchenware.mpendaemall.com/?page=inventory

Body:

```
It is time to restock at *{{1}}*, {{2}}.

Products running low: *{{3}}*
{{4}}

Open your inventory to see them all.
```

Example values:

1. Zawadi Store
2. 24 December 2026
3. 2
4. Rose gold watch (none left), Sling bag (4 left)

## shop_low_stock_sw

- Language: Swahili (`sw`)
- Category: Utility
- Header: Bidhaa zinakaribia kuisha
- Footer: Badilisha ripoti zako kwenye mfumo wa duka
- Button (visit website): Fungua stoo, https://kitchenware.mpendaemall.com/?page=inventory

Body:

```
Ni wakati wa kuongeza bidhaa *{{1}}*, {{2}}.

Bidhaa zinazokaribia kuisha: *{{3}}*
{{4}}

Fungua stoo kuziona zote.
```

Example values:

1. Zawadi Store
2. 24 Desemba 2026
3. 2
4. Rose gold watch (zimeisha), Sling bag (zimebaki 4)
