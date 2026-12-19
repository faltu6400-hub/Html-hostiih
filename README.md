# HTML Host Pro — Full Website

Ye ek complete **HTML Hosting Website** hai (bina Telegram Bot polling error ke). Isme user login/register, HTML upload/host, Delete file, Refer & Earn, Add Money (`@xenonask9`), Channels, aur poora Admin Panel hai.

## Render Par Deploy Kaise Karein
1. Saari files apne GitHub repo mein upload karein (Private repo rakhein).
2. Render par **Web Service** banayein:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app`
3. **Environment Variables** add karein:
   - `SECRET_KEY` = koi bhi random lamba text (e.g. `my-super-secret-9988`)
   - `ADMIN_USERNAME` = `xenonask9`
   - `ADMIN_PASSWORD` = apna strong admin password (default: `admin123`)
   - `HOST_COST` = `10`
   - `DEFAULT_REF_REWARD` = `5`
   - `BASE_URL` = aapka Render URL (e.g. `https://html-hostiih-1.onrender.com`)

## Default Admin Login
- **Username:** `xenonask9`
- **Password:** `admin123` (Deploy ke baad Environment Variable `ADMIN_PASSWORD` se zaroor badal lein!)
