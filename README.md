# ChefAI/CookingINA — Flask + PostgreSQL

A Filipino recipe web app with AI-powered features, built with Flask and PostgreSQL.

## Project Structure

```
chefai/
├── app.py                    ← Flask application (all routes & logic)
├── requirements.txt          ← Python dependencies
├── database/
│   └── schema.sql            ← PostgreSQL schema (run once to set up tables)
├── static/
│   ├── css/
│   │   └── style.css         ← All styles (dark mode, cards, modal, forms, etc.)
│   ├── js/
│   │   └── script.js         ← All JavaScript (modal, AJAX, TTS, voice search, etc.)
│   └── uploads/              ← User-uploaded images (auto-created)
└── templates/                ← Jinja2 HTML templates
    ├── index.html            ← Home page (recipe grid, search, filters)
    ├── login.html            ← Login page
    ├── register.html         ← Registration page
    ├── profile.html          ← User profile page
    ├── edit_profile.html     ← Edit profile (bio, avatar)
    ├── my_recipes.html       ← User's own recipes (with edit/delete)
    ├── add_recipe.html       ← Add new recipe form
    └── edit_recipe.html      ← Edit existing recipe form
```

## Setup Instructions

### 1. Install Python dependencies

```bash
pip install flask psycopg2-binary werkzeug
```

### 2. Create the PostgreSQL database

```bash
createdb chefai
psql chefai < database/schema.sql
```

### 3. Set environment variables (optional)

```bash
export SECRET_KEY="your-secret-key-here"
export DATABASE_URL="postgresql://localhost/chefai"
```

Default `DATABASE_URL` is `postgresql://localhost/chefai`.

### 4. Run the app

```bash
python app.py
```

The app will:
- Auto-create the `static/uploads/` folder
- Seed the database with 10 sample Filipino recipes on first run
- Start on http://127.0.0.1:5000

### 5. Demo account

After seeding, a demo account is created:
- **Username:** `chef_admin`
- **Password:** `demo1234`

## Features

| Feature | Details |
|---|---|
| Authentication | Register, login, logout with secure bcrypt password hashing |
| Recipe CRUD | Create, read, edit, delete your own recipes |
| Image Upload | Upload recipe photos and profile pictures |
| Search | Search by recipe name, ingredient, or allergen |
| Filters | All / Spicy / Quick / Budget / Favorites |
| Favorites | Save recipes with a heart button (AJAX, no page reload) |
| Ratings | 1–5 star ratings per recipe (AJAX) |
| Reviews | Post and delete comments on any recipe (AJAX) |
| Voice Search | Speak to search using Web Speech API |
| Text-to-Speech | Hands-free cooking mode reads out all steps |
| Dark Mode | Toggle with persistence via localStorage |
| Responsive | Mobile-friendly layout |
| Profile Pages | Public profile with stats, bio, avatar, and recipe list |

## Tech Stack

- **Backend:** Python / Flask
- **Database:** PostgreSQL + psycopg2
- **Auth:** Session-based (Flask sessions) + Werkzeug password hashing
- **Frontend:** Vanilla JS + Jinja2 templates
- **Fonts:** Fraunces (display) + Outfit (body) via Google Fonts
- **No frontend framework** — pure HTML/CSS/JS for simplicity

## Database Schema

| Table | Description |
|---|---|
| `users` | Accounts with username, email, password hash, bio, avatar |
| `recipes` | Recipe metadata (name, description, emoji, image, cook time, tags) |
| `ingredients` | Ingredients with prices, linked to recipes |
| `recipe_steps` | Ordered cooking instructions |
| `recipe_allergens` | Allergen tags per recipe |
| `favorites` | User–recipe favorites (many-to-many) |
| `ratings` | 1–5 star ratings per user per recipe |
| `reviews` | Free-text comments on recipes |


##THIS IS FOR A SCHOOL PROJECT!!
