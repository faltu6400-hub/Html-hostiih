# HTML HOST VIP — Telegram Bot + Mini App (All-in-One)

Ek hi **`app.py`** me Telegram Bot + Mini App (WebApp) + HTML Hosting + Refer & Earn (`₹5.5` default) + Global Chat with Stickers + Full Admin Panel!

## Render Deploy Setup
1. Is folder ki saari files GitHub repo ke **root** me upload karein.
2. Render me **Start Command**:
   `gunicorn app:app --workers 1 --threads 8 --timeout 120`
3. Render **Environment Variables** me ye add karein:
   - `BOT_TOKEN` = BotFather se mila naya token
   - `ADMIN_ID` = `6192397919` (aapka Telegram numeric ID)
   - `SUPPORT_USERNAME` = `xenonask9` (bina `@` ke)
   - `SECRET_KEY` = koi bhi random secret string
   - `BASE_URL` = aapka Render URL (e.g. `https://html-hostiih-1.onrender.com`, optional agar Render auto-detect kare)
4. Deploy hone ke baad browser me ek baar ye URL open karein (webhook auto-set check):
   `https://<your-render-url>/setup-webhook`
5. Telegram bot pe `/start` bhejein — **Open Mini App** + saare bot buttons ready milenge!

## Note (Webhook)
Ye bot **Webhook mode** me chalta hai, isliye Render pe `409 Conflict` error kabhi nahi aata.
