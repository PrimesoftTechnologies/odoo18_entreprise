# TechLink Backend (Odoo 18)

## 1. Install (fanya backup ya database kwanza)
1. Nakili folder `techlink_backend_odoo` kwenye addons path ya server ya Odoo.
2. Kwenye `odoo.conf` hakikisha:

       dbfilter = ^demo\.odoo\.co\.tz$
       proxy_mode = True

   `dbfilter` ni LAZIMA: frontend haitumi jina la database, bila hiyo /api/ inatoa 404.
   Kama server ina database au tovuti nyingine, dbfilter hii itazificha; wasiliana na msimamizi kwanza.
3. Restart Odoo, kisha: Apps > Update Apps List > tafuta "TechLink Backend" > Install.
   Au: `odoo-bin -c odoo.conf -d demo.odoo.co.tz -i techlink_backend_odoo --stop-after-init`

## 2. Mipangilio baada ya install (Settings > Technical > System Parameters)
- `web.base.url` = `https://demo.odoo.co.tz`
- `web.base.url.freeze` = `True`
- `techlink.cors_origins` (hiari). Default: `https://techlinktanzania.co.tz,https://www.techlinktanzania.co.tz`
  Kwa majaribio ya local ongeza `,http://localhost:5173`
- Settings > Technical > Outgoing Mail Servers: weka SMTP (code za password na invoice zinahitaji hii).
- Kwenye Nginx: `client_max_body_size 25m;`
- Badilisha password ya admin iwe imara.

## 3. Frontend (techlinktanzania.co.tz)
Weka hizi kwenye hosting (au `.env`), kisha build na deploy upya:

    VITE_API_URL=https://demo.odoo.co.tz/api
    VITE_MEDIA_URL=https://demo.odoo.co.tz

Ingia kwenye tovuti kama Admin ukitumia login na password ya admin wa Odoo.

## 4. Mtiririko wa kazi (menu "TechLink" ndani ya Odoo)
1. Company inajisajili > Users > Software Companies > Verify.
2. Malipo: Billing > Payments > Verify Payment (subscription inaanza).
3. Business inatuma project > Projects > Approve & Publish.
4. Company zilizo verified na zenye subscription zinapata lead, kisha zinatuma proposal.
5. Business inakubali proposal.

## Ambavyo havijajumuishwa
- Malipo ya moja kwa moja (M-Pesa API n.k.): uhakiki ni wa mikono.
- SMS, 2FA na daily digest: swichi zinahifadhiwa tu, hazifanyi kazi bado.
- Email za arifa: arifa ni za ndani ya mfumo tu.
- Kuhamisha data kutoka backend ya zamani (Render).
- Namba za malipo kwenye ukurasa wa Subscription zimeandikwa ndani ya frontend.
- Session ya login ni saa 24 (frontend haifanyi token refresh).
