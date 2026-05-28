"""
ChefAI — Flask + PostgreSQL Backend
=====================================
Run:
    pip install flask flask-login psycopg2-binary werkzeug
    createdb chefai
    psql chefai < database/schema.sql
    python app.py
"""

import os
import json
import psycopg2
import psycopg2.extras
from flask import (Flask, render_template, request, redirect, url_for,
                   session, flash, jsonify, g)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from datetime import datetime

# ── App setup ──────────────────────────────────────────────────────────────
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'chefai-secret-key-change-in-prod')

UPLOAD_FOLDER   = os.path.join('static', 'uploads')
ALLOWED_EXT     = {'jpg', 'jpeg', 'png', 'webp'}
DB_URL          = os.environ.get('DATABASE_URL', 'postgresql://localhost/chefai')

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# ── Database helpers ────────────────────────────────────────────────────────

def get_db():
    if 'db' not in g:
        g.db = psycopg2.connect(DB_URL, cursor_factory=psycopg2.extras.RealDictCursor)
    return g.db

@app.teardown_appcontext
def close_db(e=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()

def query(sql, params=(), one=False, commit=False):
    db  = get_db()
    cur = db.cursor()
    cur.execute(sql, params)
    if commit:
        db.commit()
        cur.close()
        return None
    rows = cur.fetchone() if one else cur.fetchall()
    cur.close()
    return rows

def execute(sql, params=()):
    db  = get_db()
    cur = db.cursor()
    cur.execute(sql, params)
    db.commit()
    try:
        row = cur.fetchone()
        cur.close()
        return row
    except Exception:
        cur.close()
        return None


# ── Auth helpers ────────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to continue.', 'info')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def current_user():
    if 'user_id' in session:
        return query('SELECT * FROM users WHERE id = %s', (session['user_id'],), one=True)
    return None

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXT


# ── Context processor — inject user into all templates ─────────────────────

@app.context_processor
def inject_user():
    return dict(user=current_user())


# ── Recipe helper ───────────────────────────────────────────────────────────

def get_recipe_full(recipe_id):
    recipe = query('SELECT r.*, u.username, u.profile_image as uploader_img '
                   'FROM recipes r LEFT JOIN users u ON r.user_id = u.id '
                   'WHERE r.id = %s', (recipe_id,), one=True)
    if not recipe:
        return None
    recipe = dict(recipe)
    recipe['ingredients'] = query(
        'SELECT name, price FROM ingredients WHERE recipe_id = %s ORDER BY sort_order',
        (recipe_id,))
    recipe['steps'] = query(
        'SELECT instruction FROM recipe_steps WHERE recipe_id = %s ORDER BY step_num',
        (recipe_id,))
    recipe['allergens'] = [r['allergen'] for r in query(
        'SELECT allergen FROM recipe_allergens WHERE recipe_id = %s', (recipe_id,))]
    recipe['total_cost'] = sum(i['price'] for i in recipe['ingredients'])

    avg = query('SELECT ROUND(AVG(rating)::numeric,1) as avg, COUNT(*) as cnt '
                'FROM ratings WHERE recipe_id = %s', (recipe_id,), one=True)
    recipe['avg_rating']   = float(avg['avg']) if avg['avg'] else 0
    recipe['rating_count'] = avg['cnt']

    recipe['reviews'] = query(
        'SELECT rv.*, u.username, u.profile_image FROM reviews rv '
        'JOIN users u ON rv.user_id = u.id '
        'WHERE rv.recipe_id = %s ORDER BY rv.created_at DESC', (recipe_id,))
    return recipe


# ═══════════════════════════════════════════════════════════════════════════
# ROUTES
# ═══════════════════════════════════════════════════════════════════════════

# ── Home / Recipe Grid ──────────────────────────────────────────────────────

@app.route('/')
def index():
    search = request.args.get('q', '').strip()
    filt   = request.args.get('filter', 'all')

    # Build SQL
    base_sql = '''
        SELECT r.*,
               u.username,
               COALESCE(ROUND(AVG(rt.rating)::numeric,1),0) AS avg_rating,
               COUNT(DISTINCT rt.id) AS rating_count,
               COALESCE(SUM(i.price), 0) AS total_cost
        FROM recipes r
        LEFT JOIN users      u  ON r.user_id   = u.id
        LEFT JOIN ratings    rt ON rt.recipe_id = r.id
        LEFT JOIN ingredients i ON i.recipe_id  = r.id
    '''
    where_clauses = []
    params        = []

    if search:
        where_clauses.append('''(
            r.name ILIKE %s
            OR EXISTS (SELECT 1 FROM ingredients ing WHERE ing.recipe_id = r.id AND ing.name ILIKE %s)
            OR EXISTS (SELECT 1 FROM recipe_allergens al WHERE al.recipe_id = r.id AND al.allergen ILIKE %s)
        )''')
        like = f'%{search}%'
        params += [like, like, like]

    if filt == 'spicy':
        where_clauses.append('r.is_spicy = TRUE')
    elif filt == 'quick':
        where_clauses.append('r.is_quick = TRUE')
    elif filt == 'budget':
        where_clauses.append('r.is_budget = TRUE')
    elif filt == 'favorites' and 'user_id' in session:
        where_clauses.append(
            'EXISTS (SELECT 1 FROM favorites f WHERE f.recipe_id = r.id AND f.user_id = %s)')
        params.append(session['user_id'])
    elif filt == 'favorites':
        # Not logged in — show nothing
        where_clauses.append('FALSE')

    if where_clauses:
        base_sql += ' WHERE ' + ' AND '.join(where_clauses)

    base_sql += ' GROUP BY r.id, u.username ORDER BY r.created_at DESC'

    recipes = query(base_sql, tuple(params))

    # Favorite IDs for current user
    fav_ids = set()
    if 'user_id' in session:
        favs = query('SELECT recipe_id FROM favorites WHERE user_id = %s',
                     (session['user_id'],))
        fav_ids = {f['recipe_id'] for f in favs}

    return render_template('index.html',
                           recipes=recipes,
                           fav_ids=fav_ids,
                           search=search,
                           active_filter=filt)


# ── Recipe Detail (AJAX for modal) ─────────────────────────────────────────

@app.route('/recipe/<int:recipe_id>')
def recipe_detail(recipe_id):
    recipe = get_recipe_full(recipe_id)
    if not recipe:
        return jsonify({'error': 'Not found'}), 404

    user_rating = None
    if 'user_id' in session:
        row = query('SELECT rating FROM ratings WHERE user_id=%s AND recipe_id=%s',
                    (session['user_id'], recipe_id), one=True)
        user_rating = row['rating'] if row else None

    is_fav = False
    if 'user_id' in session:
        row = query('SELECT 1 FROM favorites WHERE user_id=%s AND recipe_id=%s',
                    (session['user_id'], recipe_id), one=True)
        is_fav = bool(row)

    # Convert RealDictRow objects to plain dicts for JSON serialisation
    recipe['ingredients'] = [dict(i) for i in recipe['ingredients']]
    recipe['steps']       = [dict(s) for s in recipe['steps']]
    recipe['reviews']     = [dict(r) for r in recipe['reviews']]
    recipe['is_fav']      = is_fav
    recipe['user_rating'] = user_rating
    recipe['logged_in']   = 'user_id' in session
    recipe['session_uid'] = session.get('user_id')

    return jsonify(recipe)


# ── Toggle Favourite (AJAX) ─────────────────────────────────────────────────

@app.route('/favorite/<int:recipe_id>', methods=['POST'])
@login_required
def toggle_favorite(recipe_id):
    uid = session['user_id']
    existing = query('SELECT id FROM favorites WHERE user_id=%s AND recipe_id=%s',
                     (uid, recipe_id), one=True)
    if existing:
        execute('DELETE FROM favorites WHERE user_id=%s AND recipe_id=%s', (uid, recipe_id))
        return jsonify({'status': 'removed'})
    else:
        execute('INSERT INTO favorites (user_id, recipe_id) VALUES (%s,%s)', (uid, recipe_id))
        return jsonify({'status': 'added'})


# ── Rate Recipe (AJAX) ──────────────────────────────────────────────────────

@app.route('/rate/<int:recipe_id>', methods=['POST'])
@login_required
def rate_recipe(recipe_id):
    rating = int(request.json.get('rating', 0))
    if not 1 <= rating <= 5:
        return jsonify({'error': 'Invalid rating'}), 400
    uid = session['user_id']
    execute('''
        INSERT INTO ratings (user_id, recipe_id, rating)
        VALUES (%s,%s,%s)
        ON CONFLICT (user_id, recipe_id) DO UPDATE SET rating = EXCLUDED.rating
    ''', (uid, recipe_id, rating))
    avg = query('SELECT ROUND(AVG(rating)::numeric,1) as avg, COUNT(*) as cnt '
                'FROM ratings WHERE recipe_id=%s', (recipe_id,), one=True)
    return jsonify({'avg': float(avg['avg']), 'cnt': avg['cnt']})


# ── Post Review (AJAX) ──────────────────────────────────────────────────────

@app.route('/review/<int:recipe_id>', methods=['POST'])
@login_required
def post_review(recipe_id):
    comment = request.json.get('comment', '').strip()
    if not comment:
        return jsonify({'error': 'Empty comment'}), 400
    uid = session['user_id']
    row = execute('''
        INSERT INTO reviews (user_id, recipe_id, comment)
        VALUES (%s,%s,%s) RETURNING id, created_at
    ''', (uid, recipe_id, comment))
    user = current_user()
    return jsonify({
        'id': row['id'],
        'username': user['username'],
        'profile_image': user['profile_image'],
        'comment': comment,
        'created_at': row['created_at'].strftime('%b %d, %Y')
    })


# ── Delete Review (AJAX) ────────────────────────────────────────────────────

@app.route('/review/<int:review_id>/delete', methods=['POST'])
@login_required
def delete_review(review_id):
    uid = session['user_id']
    rev = query('SELECT user_id FROM reviews WHERE id=%s', (review_id,), one=True)
    if not rev or rev['user_id'] != uid:
        return jsonify({'error': 'Forbidden'}), 403
    execute('DELETE FROM reviews WHERE id=%s', (review_id,))
    return jsonify({'status': 'deleted'})


# ── AUTH ────────────────────────────────────────────────────────────────────

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        email    = request.form['email'].strip().lower()
        password = request.form['password']
        confirm  = request.form['confirm']

        if password != confirm:
            flash('Passwords do not match.', 'error')
            return redirect(url_for('register'))

        if query('SELECT id FROM users WHERE username=%s OR email=%s',
                 (username, email), one=True):
            flash('Username or email already taken.', 'error')
            return redirect(url_for('register'))

        pw_hash = generate_password_hash(password)
        row = execute(
            'INSERT INTO users (username,email,password_hash) VALUES (%s,%s,%s) RETURNING id',
            (username, email, pw_hash))
        session['user_id']  = row['id']
        session['username'] = username
        flash('Welcome to ChefAI! 🍽️', 'success')
        return redirect(url_for('index'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        identifier = request.form['identifier'].strip()
        password   = request.form['password']

        user = query('SELECT * FROM users WHERE email=%s OR username=%s',
                     (identifier, identifier), one=True)
        if user and check_password_hash(user['password_hash'], password):
            session['user_id']  = user['id']
            session['username'] = user['username']
            flash(f'Welcome back, {user["username"]}! 👋', 'success')
            return redirect(url_for('index'))

        flash('Invalid credentials. Try again.', 'error')

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out. Come cook again soon! 👋', 'info')
    return redirect(url_for('index'))


# ── USER PROFILE ────────────────────────────────────────────────────────────

@app.route('/user/<username>')
def user_profile(username):
    profile_user = query('SELECT * FROM users WHERE username=%s', (username,), one=True)
    if not profile_user:
        flash('User not found.', 'error')
        return redirect(url_for('index'))

    recipes = query('''
        SELECT r.*,
               COALESCE(ROUND(AVG(rt.rating)::numeric,1),0) AS avg_rating,
               COUNT(DISTINCT rt.id) AS rating_count,
               COALESCE(SUM(i.price),0) AS total_cost
        FROM recipes r
        LEFT JOIN ratings     rt ON rt.recipe_id = r.id
        LEFT JOIN ingredients i  ON i.recipe_id  = r.id
        WHERE r.user_id = %s
        GROUP BY r.id
        ORDER BY r.created_at DESC
    ''', (profile_user['id'],))

    total_reviews = query(
        'SELECT COUNT(*) as cnt FROM reviews rv JOIN recipes r ON rv.recipe_id = r.id '
        'WHERE r.user_id = %s', (profile_user['id'],), one=True)

    overall_avg = query('''
        SELECT ROUND(AVG(rt.rating)::numeric,1) as avg
        FROM ratings rt JOIN recipes r ON rt.recipe_id = r.id
        WHERE r.user_id = %s
    ''', (profile_user['id'],), one=True)

    fav_ids = set()
    if 'user_id' in session:
        favs = query('SELECT recipe_id FROM favorites WHERE user_id=%s', (session['user_id'],))
        fav_ids = {f['recipe_id'] for f in favs}

    return render_template('profile.html',
                           profile_user=profile_user,
                           recipes=recipes,
                           fav_ids=fav_ids,
                           total_reviews=total_reviews['cnt'],
                           overall_avg=float(overall_avg['avg']) if overall_avg['avg'] else 0)


@app.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def edit_profile():
    uid  = session['user_id']
    user = current_user()

    if request.method == 'POST':
        bio      = request.form.get('bio', '').strip()
        img_path = user['profile_image']

        if 'profile_image' in request.files:
            f = request.files['profile_image']
            if f and f.filename and allowed_file(f.filename):
                filename = secure_filename(f'{uid}_profile_{f.filename}')
                f.save(os.path.join(UPLOAD_FOLDER, filename))
                img_path = f'uploads/{filename}'

        execute('UPDATE users SET bio=%s, profile_image=%s WHERE id=%s',
                (bio, img_path, uid))
        flash('Profile updated!', 'success')
        return redirect(url_for('user_profile', username=session['username']))

    return render_template('edit_profile.html', user=user)


# ── MY RECIPES ──────────────────────────────────────────────────────────────

@app.route('/my-recipes')
@login_required
def my_recipes():
    uid = session['user_id']
    recipes = query('''
        SELECT r.*,
               COALESCE(ROUND(AVG(rt.rating)::numeric,1),0) AS avg_rating,
               COUNT(DISTINCT rt.id) AS rating_count,
               COALESCE(SUM(i.price),0) AS total_cost
        FROM recipes r
        LEFT JOIN ratings     rt ON rt.recipe_id = r.id
        LEFT JOIN ingredients i  ON i.recipe_id  = r.id
        WHERE r.user_id = %s
        GROUP BY r.id
        ORDER BY r.created_at DESC
    ''', (uid,))

    fav_ids = {f['recipe_id'] for f in
               query('SELECT recipe_id FROM favorites WHERE user_id=%s', (uid,))}
    return render_template('my_recipes.html', recipes=recipes, fav_ids=fav_ids)


# ── ADD RECIPE ──────────────────────────────────────────────────────────────

@app.route('/recipe/add', methods=['GET', 'POST'])
@login_required
def add_recipe():
    if request.method == 'POST':
        uid         = session['user_id']
        name        = request.form['name'].strip()
        description = request.form['description'].strip()
        emoji       = request.form.get('emoji', '🍽️').strip() or '🍽️'
        cook_time   = request.form['cook_time'].strip()
        servings    = int(request.form.get('servings', 4))
        is_spicy    = 'is_spicy'  in request.form
        is_quick    = 'is_quick'  in request.form
        is_budget   = 'is_budget' in request.form

        img_path = ''
        if 'image' in request.files:
            f = request.files['image']
            if f and f.filename and allowed_file(f.filename):
                filename = secure_filename(f'{uid}_{f.filename}')
                f.save(os.path.join(UPLOAD_FOLDER, filename))
                img_path = f'uploads/{filename}'

        row = execute('''
            INSERT INTO recipes (user_id, name, description, emoji, image_path,
                                 cook_time, servings, is_spicy, is_quick, is_budget)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id
        ''', (uid, name, description, emoji, img_path, cook_time,
              servings, is_spicy, is_quick, is_budget))
        rid = row['id']

        # Ingredients
        ing_names  = request.form.getlist('ing_name[]')
        ing_prices = request.form.getlist('ing_price[]')
        for idx, (iname, iprice) in enumerate(zip(ing_names, ing_prices)):
            iname = iname.strip()
            if iname:
                execute('INSERT INTO ingredients (recipe_id, name, price, sort_order) '
                        'VALUES (%s,%s,%s,%s)',
                        (rid, iname, int(iprice or 0), idx))

        # Steps
        steps = request.form.getlist('step[]')
        for idx, step in enumerate(steps, 1):
            step = step.strip()
            if step:
                execute('INSERT INTO recipe_steps (recipe_id, step_num, instruction) '
                        'VALUES (%s,%s,%s)', (rid, idx, step))

        # Allergens
        allergens = request.form.get('allergens', '').strip()
        for a in allergens.split(','):
            a = a.strip()
            if a:
                execute('INSERT INTO recipe_allergens (recipe_id, allergen) VALUES (%s,%s)',
                        (rid, a))

        flash('Recipe added! 🎉', 'success')
        return redirect(url_for('index'))

    return render_template('add_recipe.html')


# ── EDIT RECIPE ─────────────────────────────────────────────────────────────

@app.route('/recipe/<int:recipe_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_recipe(recipe_id):
    recipe = get_recipe_full(recipe_id)
    if not recipe:
        flash('Recipe not found.', 'error')
        return redirect(url_for('index'))
    if recipe['user_id'] != session['user_id']:
        flash('You can only edit your own recipes.', 'error')
        return redirect(url_for('index'))

    if request.method == 'POST':
        uid         = session['user_id']
        name        = request.form['name'].strip()
        description = request.form['description'].strip()
        emoji       = request.form.get('emoji', '🍽️').strip() or '🍽️'
        cook_time   = request.form['cook_time'].strip()
        servings    = int(request.form.get('servings', 4))
        is_spicy    = 'is_spicy'  in request.form
        is_quick    = 'is_quick'  in request.form
        is_budget   = 'is_budget' in request.form

        img_path = recipe['image_path']
        if 'image' in request.files:
            f = request.files['image']
            if f and f.filename and allowed_file(f.filename):
                filename = secure_filename(f'{uid}_{f.filename}')
                f.save(os.path.join(UPLOAD_FOLDER, filename))
                img_path = f'uploads/{filename}'

        execute('''
            UPDATE recipes SET name=%s, description=%s, emoji=%s, image_path=%s,
            cook_time=%s, servings=%s, is_spicy=%s, is_quick=%s, is_budget=%s
            WHERE id=%s
        ''', (name, description, emoji, img_path, cook_time,
              servings, is_spicy, is_quick, is_budget, recipe_id))

        # Replace ingredients / steps / allergens
        execute('DELETE FROM ingredients     WHERE recipe_id=%s', (recipe_id,))
        execute('DELETE FROM recipe_steps    WHERE recipe_id=%s', (recipe_id,))
        execute('DELETE FROM recipe_allergens WHERE recipe_id=%s', (recipe_id,))

        ing_names  = request.form.getlist('ing_name[]')
        ing_prices = request.form.getlist('ing_price[]')
        for idx, (iname, iprice) in enumerate(zip(ing_names, ing_prices)):
            iname = iname.strip()
            if iname:
                execute('INSERT INTO ingredients (recipe_id, name, price, sort_order) '
                        'VALUES (%s,%s,%s,%s)',
                        (recipe_id, iname, int(iprice or 0), idx))

        steps = request.form.getlist('step[]')
        for idx, step in enumerate(steps, 1):
            step = step.strip()
            if step:
                execute('INSERT INTO recipe_steps (recipe_id, step_num, instruction) '
                        'VALUES (%s,%s,%s)', (recipe_id, idx, step))

        allergens = request.form.get('allergens', '').strip()
        for a in allergens.split(','):
            a = a.strip()
            if a:
                execute('INSERT INTO recipe_allergens (recipe_id, allergen) VALUES (%s,%s)',
                        (recipe_id, a))

        flash('Recipe updated! ✅', 'success')
        return redirect(url_for('my_recipes'))

    return render_template('edit_recipe.html', recipe=recipe)


# ── DELETE RECIPE ───────────────────────────────────────────────────────────

@app.route('/recipe/<int:recipe_id>/delete', methods=['POST'])
@login_required
def delete_recipe(recipe_id):
    recipe = query('SELECT user_id FROM recipes WHERE id=%s', (recipe_id,), one=True)
    if not recipe or recipe['user_id'] != session['user_id']:
        flash('Forbidden.', 'error')
        return redirect(url_for('my_recipes'))
    execute('DELETE FROM recipes WHERE id=%s', (recipe_id,))
    flash('Recipe deleted.', 'info')
    return redirect(url_for('my_recipes'))


# ═══════════════════════════════════════════════════════════════════════════
# DATABASE SEED — inserts sample recipes on first run
# ═══════════════════════════════════════════════════════════════════════════

SAMPLE_RECIPES = [
    {
        'name': 'Adobo Chicken', 'emoji': '🍗', 'cook_time': '45 min',
        'servings': 4, 'is_spicy': False, 'is_quick': False, 'is_budget': True,
        'description': 'A tangy and savory Filipino staple braised in vinegar, soy sauce, and garlic.',
        'allergens': ['soy'],
        'ingredients': [
            ('Chicken', 220), ('Soy sauce', 15), ('Vinegar', 12),
            ('Garlic', 25), ('Bay leaves', 8), ('Black pepper', 10), ('Cooking oil', 20),
        ],
        'steps': [
            'Marinate chicken in soy sauce, vinegar, garlic, and pepper for 30 minutes.',
            'Heat oil in a pan over medium heat. Brown the chicken pieces on all sides.',
            'Pour the marinade over the chicken. Add bay leaves.',
            'Bring to a boil, then reduce heat to low. Simmer for 30 minutes until tender.',
            'Increase heat to reduce sauce until slightly thick. Serve over steamed rice.',
        ],
    },
    {
        'name': 'Beef Pares', 'emoji': '🍜', 'cook_time': '90 min',
        'servings': 4, 'is_spicy': False, 'is_quick': False, 'is_budget': False,
        'description': 'Melt-in-your-mouth braised beef with fragrant star anise and soy-based broth.',
        'allergens': ['soy', 'gluten'],
        'ingredients': [
            ('Beef brisket', 380), ('Soy sauce', 15), ('Sugar', 10),
            ('Star anise', 18), ('Ginger', 12), ('Garlic', 20), ('Onion', 15),
        ],
        'steps': [
            'Boil beef in water for 10 minutes. Discard water and rinse beef.',
            'In a pot, sauté garlic, ginger, and onion. Add beef and brown lightly.',
            'Add soy sauce, sugar, star anise, and enough water to cover the beef.',
            'Simmer on low heat for 60–75 minutes until beef is very tender.',
            'Serve over garlic fried rice with the broth on the side.',
        ],
    },
    {
        'name': 'Spicy Bicol Express', 'emoji': '🌶️', 'cook_time': '40 min',
        'servings': 4, 'is_spicy': True, 'is_quick': False, 'is_budget': True,
        'description': 'A fiery coconut milk stew with pork and chili peppers from Bicol region.',
        'allergens': ['shellfish'],
        'ingredients': [
            ('Pork belly', 250), ('Coconut milk', 90), ('Green chili peppers', 30),
            ('Red siling labuyo', 20), ('Shrimp paste (bagoong)', 35), ('Garlic', 15), ('Onion', 10),
        ],
        'steps': [
            'Blanch pork belly in boiling water to remove impurities. Drain and set aside.',
            'Sauté garlic and onion. Add pork and cook until lightly browned.',
            'Add shrimp paste and stir for 2 minutes.',
            'Pour in coconut milk and bring to a simmer.',
            'Add chili peppers and cook until sauce thickens, about 20 minutes. Season to taste.',
        ],
    },
    {
        'name': 'Tortang Talong', 'emoji': '🥚', 'cook_time': '20 min',
        'servings': 2, 'is_spicy': False, 'is_quick': True, 'is_budget': True,
        'description': 'Charred eggplant omelette — a beloved Filipino breakfast ready in minutes.',
        'allergens': ['eggs'],
        'ingredients': [
            ('Eggplant', 40), ('Eggs', 30), ('Onion', 15),
            ('Garlic', 10), ('Salt', 3), ('Black pepper', 2), ('Cooking oil', 15),
        ],
        'steps': [
            'Grill or broil eggplants until skin is charred and flesh is soft.',
            'Peel the charred skin. Flatten the eggplant with a fork while keeping the stem.',
            'Beat eggs with minced onion, garlic, salt, and pepper.',
            'Dip the flattened eggplant in the egg mixture.',
            'Pan-fry in hot oil until golden on both sides. Serve with banana ketchup.',
        ],
    },
    {
        'name': 'Sinigang na Baboy', 'emoji': '🍲', 'cook_time': '60 min',
        'servings': 6, 'is_spicy': False, 'is_quick': False, 'is_budget': False,
        'description': 'A sour tamarind soup with pork and fresh vegetables — the ultimate Filipino comfort food.',
        'allergens': [],
        'ingredients': [
            ('Pork ribs', 320), ('Tamarind mix', 22), ('Kangkong', 25),
            ('Eggplant', 40), ('String beans (sitaw)', 30), ('Tomatoes', 30), ('Onion', 15),
        ],
        'steps': [
            'Boil pork ribs in water for 10 minutes. Skim off impurities.',
            'Add tomatoes and onion. Continue boiling until pork is half-cooked.',
            'Dissolve tamarind mix in 2 cups water and add to the pot.',
            'Add harder vegetables (eggplant, sitaw) and cook for 5 minutes.',
            'Add kangkong, season with fish sauce. Simmer for 2 more minutes and serve hot.',
        ],
    },
    {
        'name': 'Crispy Garlic Shrimp', 'emoji': '🍤', 'cook_time': '15 min',
        'servings': 2, 'is_spicy': False, 'is_quick': True, 'is_budget': False,
        'description': 'Buttery garlicky shrimp with a golden crisp — done in under 15 minutes.',
        'allergens': ['shellfish', 'gluten'],
        'ingredients': [
            ('Shrimp', 280), ('Butter', 35), ('Garlic', 15),
            ('Lemon', 20), ('Flour', 10), ('Salt', 3), ('Chili flakes', 8),
        ],
        'steps': [
            'Pat shrimp dry. Toss lightly in flour, salt, and chili flakes.',
            'Melt butter in a pan over medium-high heat.',
            'Add minced garlic and cook until golden and fragrant.',
            'Add shrimp in a single layer and cook 2 minutes per side until pink and crispy.',
            'Squeeze lemon juice over the shrimp. Serve immediately.',
        ],
    },
    {
        'name': 'Kare-Kare', 'emoji': '🥜', 'cook_time': '120 min',
        'servings': 6, 'is_spicy': False, 'is_quick': False, 'is_budget': False,
        'description': 'Rich peanut-based stew with oxtail and vegetables, served with shrimp paste.',
        'allergens': ['peanuts', 'shellfish'],
        'ingredients': [
            ('Oxtail', 450), ('Peanut butter', 80), ('Banana blossom', 40),
            ('Eggplant', 40), ('String beans', 25), ('Annatto seeds', 20), ('Bagoong', 35),
        ],
        'steps': [
            'Boil oxtail for 90 minutes until very tender. Reserve broth.',
            'In a large pot, sauté garlic and onion. Add boiled oxtail.',
            'Dissolve annatto in broth and add to pot for color.',
            'Stir in peanut butter and ground peanuts. Simmer 15 minutes.',
            'Add vegetables and cook until tender. Serve with bagoong on the side.',
        ],
    },
    {
        'name': 'Chicken Tinola', 'emoji': '🍋', 'cook_time': '40 min',
        'servings': 4, 'is_spicy': False, 'is_quick': False, 'is_budget': True,
        'description': 'Light ginger-lemongrass chicken soup with malunggay leaves — nourishing and aromatic.',
        'allergens': [],
        'ingredients': [
            ('Chicken', 200), ('Ginger', 15), ('Malunggay leaves', 20),
            ('Green papaya', 30), ('Fish sauce (patis)', 12), ('Garlic', 10), ('Onion', 10), ('Cooking oil', 15),
        ],
        'steps': [
            'Sauté garlic, onion, and ginger in oil until fragrant.',
            'Add chicken and cook until lightly browned.',
            'Season with fish sauce and add water (about 6 cups).',
            'Bring to a boil, add green papaya, and simmer for 20 minutes.',
            'Add malunggay leaves and cook for 1 minute. Serve hot.',
        ],
    },
    {
        'name': 'Sinangag at Itlog', 'emoji': '🍳', 'cook_time': '10 min',
        'servings': 2, 'is_spicy': False, 'is_quick': True, 'is_budget': True,
        'description': 'Classic garlic fried rice with sunny-side up eggs — the ultimate Filipino breakfast.',
        'allergens': ['eggs'],
        'ingredients': [
            ('Cooked rice', 20), ('Eggs', 20), ('Garlic', 10),
            ('Cooking oil', 10), ('Salt', 2), ('Soy sauce', 8),
        ],
        'steps': [
            'Heat oil in a pan and fry minced garlic until golden and crispy.',
            'Add cold cooked rice and stir-fry over high heat for 3 minutes.',
            'Season with salt and a splash of soy sauce. Set aside.',
            'In the same pan, fry eggs sunny-side up.',
            'Plate the garlic rice with the egg on top. Serve hot.',
        ],
    },
]


def seed_db():
    """Insert sample recipes if the recipes table is empty."""
    count = query('SELECT COUNT(*) as cnt FROM recipes', one=True)
    if count and count['cnt'] > 0:
        return
    print('Seeding database with sample recipes...')

    # Create a demo user
    pw_hash = generate_password_hash('demo1234')
    row = execute(
        'INSERT INTO users (username,email,password_hash,bio) VALUES (%s,%s,%s,%s) RETURNING id',
        ('chef_admin', 'admin@chefai.com', pw_hash, 'ChefAI demo account 🍽️'))
    uid = row['id']

    for r in SAMPLE_RECIPES:
        row2 = execute('''
            INSERT INTO recipes (user_id, name, description, emoji, cook_time,
                                 servings, is_spicy, is_quick, is_budget)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id
        ''', (uid, r['name'], r['description'], r['emoji'], r['cook_time'],
              r['servings'], r['is_spicy'], r['is_quick'], r['is_budget']))
        rid = row2['id']

        for idx, (iname, iprice) in enumerate(r['ingredients']):
            execute('INSERT INTO ingredients (recipe_id, name, price, sort_order) '
                    'VALUES (%s,%s,%s,%s)', (rid, iname, iprice, idx))

        for idx, step in enumerate(r['steps'], 1):
            execute('INSERT INTO recipe_steps (recipe_id, step_num, instruction) '
                    'VALUES (%s,%s,%s)', (rid, idx, step))

        for allergen in r['allergens']:
            execute('INSERT INTO recipe_allergens (recipe_id, allergen) VALUES (%s,%s)',
                    (rid, allergen))

    print(f'Seeded {len(SAMPLE_RECIPES)} recipes.')


# ── Entry point ─────────────────────────────────────────────────────────────
if __name__ == '__main__':
    with app.app_context():
        seed_db()
    app.run(debug=True)
