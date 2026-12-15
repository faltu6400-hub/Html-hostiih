# Telegram HTML Hosting Bot + Mini App

## Features
- **Admin (`6192397919`)**: Unlimited free HTML hosting + full Admin Panel (`/admin`).
- **Users**: Pay `10` per HTML host, Refer & Earn, Add Money (`@xenonask9`), Delete own hosted files.
- **Admin Panel**:
  - Change Referral Reward amount
  - Add Money to any User ID
  - View all hosted files (user details, link, date) & delete any host
  - Add/Remove Force-Join Channels
  - Broadcast message to all users
- **Telegram Mini App**: Upload `.html` or paste HTML code directly inside Telegram (`/webapp`).

## GitHub & Hosting Guide
1. **GitHub**: Create a **Private** repository on GitHub and push all files (never commit `.env` with your real `BOT_TOKEN`).
2. **Deploy (Render / Koyeb / Railway / VPS)**:
   - Connect your GitHub repo.
   - Set **Build Command**: `pip install -r requirements.txt`
   - Set **Start Command**: `python bot.py`
   - Add **Environment Variables**: `BOT_TOKEN`, `ADMIN_ID`, `ADMIN_USERNAME`, `BASE_URL` (your HTTPS app URL), `HOST_COST`, `DEFAULT_REF_REWARD`.
3. **Mini App Setup**:
   - Once `BASE_URL` is `https://...`, the **Open Mini App** button in the bot automatically works!
   - You can also set the Menu Button in `@BotFather` -> `/mybots` -> Bot Settings -> Menu Button -> `https://your-domain/webapp`.
