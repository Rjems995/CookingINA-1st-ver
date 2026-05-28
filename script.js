/* ============================================================
   ChefAI — Main JavaScript (Flask/Backend Version)
   All recipe data comes from the server; JS handles:
     - Dark mode toggle (localStorage)
     - Recipe modal (AJAX fetch from /recipe/<id>)
     - Favorites toggle (AJAX POST to /favorite/<id>)
     - Star rating (AJAX POST to /rate/<id>)
     - Reviews/comments (AJAX POST/DELETE)
     - Voice search (Web Speech API)
     - Text-to-speech / hands-free cooking mode
     - Toast notifications
     - Filter navigation (form submit / URL params)
     - Add/Edit recipe form helpers
   ============================================================ */

'use strict';


/* ============================================================
   GLOBAL STATE
   ============================================================ */

let darkMode         = localStorage.getItem('chefai_dark') === '1';
let speechSynth      = window.speechSynthesis;
let currentUtterance = null;
let recognition      = null;

// Apply saved dark mode immediately (prevents flash)
if (darkMode) document.body.classList.add('dark');
updateThemeBtn();


/* ============================================================
   DARK MODE TOGGLE
   ============================================================ */

function updateThemeBtn() {
  const btn = document.getElementById('themeBtn');
  if (btn) btn.textContent = darkMode ? '☀️' : '🌙';
}

function toggleTheme() {
  darkMode = !darkMode;
  document.body.classList.toggle('dark', darkMode);
  localStorage.setItem('chefai_dark', darkMode ? '1' : '0');
  updateThemeBtn();
}


/* ============================================================
   FILTER NAVIGATION
   Filters update the page URL via form submission so results
   are server-rendered, maintaining full-page search.
   ============================================================ */

function setFilter(filter, btn) {
  // Update hidden input & submit the search form
  const hiddenFilter = document.getElementById('hiddenFilter');
  const searchForm   = document.getElementById('searchForm');
  const searchInput  = document.getElementById('searchInput');

  if (hiddenFilter) hiddenFilter.value = filter;

  // Clear search text when switching filters (except "all")
  if (filter !== 'all' && searchInput) searchInput.value = '';

  if (searchForm) {
    searchForm.submit();
  } else {
    // Fallback: redirect with query params
    window.location.href = `/?filter=${filter}`;
  }
}


/* ============================================================
   RECIPE MODAL (AJAX)
   Opens a modal populated with data from /recipe/<id>
   ============================================================ */

async function openRecipe(recipeId) {
  stopTTS();

  const overlay = document.getElementById('modalOverlay');
  const modal   = document.getElementById('modal');
  if (!overlay || !modal) return;

  // Show loading state
  modal.innerHTML = `
    <div class="modal-body" style="text-align:center;padding:60px 28px">
      <div style="font-size:48px;margin-bottom:16px">🍳</div>
      <p style="color:var(--text3);font-weight:300">Loading recipe...</p>
    </div>`;
  overlay.style.display = 'flex';
  document.body.style.overflow = 'hidden';

  try {
    const res  = await fetch(`/recipe/${recipeId}`);
    if (!res.ok) throw new Error('Not found');
    const r    = await res.json();

    const isFav       = r.is_fav;
    const userRating  = r.user_rating || 0;
    const stepsText   = r.steps.map(s => s.instruction).join('. ');
    const totalCost   = r.ingredients.reduce((sum, i) => sum + i.price, 0);

    // Image or emoji
    const imgHtml = r.image_path
      ? `<img src="/static/${r.image_path}" alt="${escHtml(r.name)}" onerror="this.parentElement.innerHTML='${escHtml(r.emoji)}'">` 
      : escHtml(r.emoji);

    // Allergen badge
    const allergenBadge = r.allergens && r.allergens.length
      ? `<span class="badge badge-allergen">⚠️ Allergens: ${escHtml(r.allergens.join(', '))}</span>`
      : `<span class="badge" style="background:var(--green-bg);color:var(--green)">✅ No major allergens</span>`;

    // Uploader credit
    const uploaderHtml = r.username
      ? `<div class="modal-uploader">Recipe by <a href="/user/${escHtml(r.username)}">${escHtml(r.username)}</a></div>`
      : '';

    // Star rating (only shown when logged in)
    const ratingHtml = r.logged_in ? `
      <div class="star-row" id="starRow" data-recipe="${r.id}">
        ${[1,2,3,4,5].map(n => `
          <span class="star ${n <= userRating ? 'active' : ''}"
                data-val="${n}"
                onclick="submitRating(${r.id}, ${n})"
                onmouseover="highlightStars(${n})"
                onmouseout="resetStars(${r.id}, ${userRating})">★</span>
        `).join('')}
        <span class="star-label" id="starLabel">
          ${r.avg_rating > 0 ? `⭐ ${r.avg_rating} (${r.rating_count} ratings)` : 'Rate this recipe'}
        </span>
      </div>` : `
      <div class="star-row">
        <span class="star-label">
          ${r.avg_rating > 0 ? `⭐ ${r.avg_rating} (${r.rating_count} ratings)` : 'No ratings yet'}
        </span>
        <a href="/login" style="font-size:12px;color:var(--accent);margin-left:8px">Log in to rate</a>
      </div>`;

    // Reviews
    const reviewFormHtml = r.logged_in ? `
      <div class="review-form">
        <textarea id="reviewInput" rows="2" placeholder="Add a comment..."></textarea>
        <button onclick="submitReview(${r.id})">Post</button>
      </div>` : `
      <p style="font-size:13px;color:var(--text3);font-weight:300;margin-bottom:16px">
        <a href="/login" style="color:var(--accent)">Log in</a> to leave a review.
      </p>`;

    const reviewsHtml = r.reviews && r.reviews.length
      ? r.reviews.map(rv => renderReview(rv, r.session_uid)).join('')
      : `<p style="font-size:13px;color:var(--text3);font-weight:300">No reviews yet. Be the first!</p>`;

    modal.innerHTML = `
      <div class="modal-img">${imgHtml}</div>
      <div class="modal-body">

        <div class="modal-header">
          <div class="modal-title">${escHtml(r.name)}</div>
          <button class="close-btn" onclick="closeModal()">✕</button>
        </div>

        ${uploaderHtml}

        <div class="card-badges" style="margin-bottom:14px">
          ${r.is_spicy  ? '<span class="badge badge-spicy">🌶️ Spicy</span>'            : ''}
          ${r.is_quick  ? '<span class="badge badge-quick">⚡ Quick Meal</span>'        : ''}
          ${r.is_budget ? '<span class="badge badge-budget">💰 Budget-Friendly</span>' : ''}
          ${allergenBadge}
        </div>

        <div class="modal-meta">
          <span>⏱ ${escHtml(r.cook_time)}</span>
          <span>👥 ${r.servings} servings</span>
          <span>🍴 ${r.ingredients.length} ingredients</span>
        </div>

        <p style="color:var(--text2);font-size:14px;margin-bottom:18px;line-height:1.7;font-weight:300;font-style:italic">
          ${escHtml(r.description)}
        </p>

        ${ratingHtml}

        <div class="tts-bar">
          <button class="tts-btn" id="ttsBtn" onclick="toggleTTS(${JSON.stringify(stepsText)})">
            🔊 Read Instructions
          </button>
          <div class="tts-label">Hands-free cooking mode</div>
          <button class="fav-btn ${isFav ? 'active' : ''}" id="modalFav"
                  onclick="handleFav(${r.id}, this)">
            ${isFav ? '❤️' : '🤍'}
          </button>
        </div>

        <div class="section-head">🧺 Ingredients</div>
        <ul class="ingredient-list">
          ${r.ingredients.map(i => `
            <li>
              <span>${escHtml(i.name)}</span>
              <span class="ing-price">₱${Number(i.price).toLocaleString()}</span>
            </li>`).join('')}
        </ul>

        <div class="total-cost">
          <span class="label">💰 Total Estimated Cost</span>
          <span class="amount">₱${totalCost.toLocaleString()}</span>
        </div>

        <div class="section-head">👨‍🍳 Cooking Instructions</div>
        <ol class="steps-list">
          ${r.steps.map((s, idx) => `
            <li class="step">
              <div class="step-num">${idx + 1}</div>
              <div class="step-text">${escHtml(s.instruction)}</div>
            </li>`).join('')}
        </ol>

        <div class="reviews-section">
          <div class="section-head">💬 Reviews</div>
          ${reviewFormHtml}
          <div id="reviewList">${reviewsHtml}</div>
        </div>

      </div>`;

  } catch (err) {
    modal.innerHTML = `
      <div class="modal-body" style="text-align:center;padding:60px 28px">
        <div style="font-size:48px;margin-bottom:16px">⚠️</div>
        <p style="color:var(--text3);font-weight:300">Failed to load recipe. Try again.</p>
        <button class="close-btn" onclick="closeModal()" style="margin-top:16px;width:auto;padding:8px 20px;border-radius:50px">Close</button>
      </div>`;
  }
}

function renderReview(rv, sessionUid) {
  const avatarHtml = rv.profile_image
    ? `<img src="/static/${rv.profile_image}" alt="">`
    : '👤';
  const canDelete  = sessionUid && rv.user_id === sessionUid;
  return `
    <div class="review-item" id="review-${rv.id}">
      <div class="review-avatar">${avatarHtml}</div>
      <div class="review-content">
        <div class="review-meta">
          <strong>${escHtml(rv.username)}</strong> · ${rv.created_at}
          ${canDelete ? `<button class="review-delete" onclick="deleteReview(${rv.id})">✕ Delete</button>` : ''}
        </div>
        <div class="review-text">${escHtml(rv.comment)}</div>
      </div>
    </div>`;
}

function closeModal() {
  stopTTS();
  const overlay = document.getElementById('modalOverlay');
  if (overlay) overlay.style.display = 'none';
  document.body.style.overflow = '';
}

// Close modal on Escape key
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') closeModal();
});


/* ============================================================
   FAVORITES (AJAX)
   ============================================================ */

async function handleFav(recipeId, btn) {
  if (typeof LOGGED_IN !== 'undefined' && !LOGGED_IN) {
    showToast('Please log in to save favorites');
    window.location.href = '/login';
    return;
  }

  try {
    const res  = await fetch(`/favorite/${recipeId}`, { method: 'POST' });
    if (res.status === 401 || res.redirected) {
      showToast('Please log in to save favorites');
      return;
    }
    const data = await res.json();

    if (data.status === 'added') {
      btn.textContent = '❤️';
      btn.classList.add('active');
      showToast('Added to favorites ❤️');
    } else {
      btn.textContent = '🤍';
      btn.classList.remove('active');
      showToast('Removed from favorites');
    }

    // Sync card button on the grid if modal fav was clicked
    const cardBtn = document.querySelector(`.fav-btn[data-recipe="${recipeId}"]`);
    if (cardBtn && cardBtn !== btn) {
      cardBtn.textContent = btn.textContent;
      cardBtn.classList.toggle('active', data.status === 'added');
    }
  } catch (err) {
    showToast('Something went wrong. Try again.');
  }
}


/* ============================================================
   STAR RATING (AJAX)
   ============================================================ */

function highlightStars(n) {
  document.querySelectorAll('#starRow .star').forEach(s => {
    s.classList.toggle('active', Number(s.dataset.val) <= n);
  });
}

function resetStars(recipeId, currentRating) {
  document.querySelectorAll('#starRow .star').forEach(s => {
    s.classList.toggle('active', Number(s.dataset.val) <= currentRating);
  });
}

async function submitRating(recipeId, rating) {
  try {
    const res  = await fetch(`/rate/${recipeId}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rating })
    });
    if (!res.ok) throw new Error();
    const data = await res.json();

    const label = document.getElementById('starLabel');
    if (label) label.textContent = `⭐ ${data.avg} (${data.cnt} ratings)`;
    showToast(`Rated ${rating} star${rating > 1 ? 's' : ''}!`);
  } catch {
    showToast('Could not submit rating. Try again.');
  }
}


/* ============================================================
   REVIEWS / COMMENTS (AJAX)
   ============================================================ */

async function submitReview(recipeId) {
  const input   = document.getElementById('reviewInput');
  const comment = input ? input.value.trim() : '';
  if (!comment) return;

  try {
    const res  = await fetch(`/review/${recipeId}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ comment })
    });
    if (!res.ok) throw new Error();
    const rv   = await res.json();

    const list = document.getElementById('reviewList');
    if (list) {
      // Remove "no reviews" message if present
      const noReview = list.querySelector('p');
      if (noReview) noReview.remove();

      list.insertAdjacentHTML('afterbegin', renderReview(rv, rv.id ? SESSION_USER_ID : null));
    }
    input.value = '';
    showToast('Review posted! 🎉');
  } catch {
    showToast('Could not post review. Try again.');
  }
}

async function deleteReview(reviewId) {
  if (!confirm('Delete this review?')) return;
  try {
    const res = await fetch(`/review/${reviewId}/delete`, { method: 'POST' });
    if (!res.ok) throw new Error();
    const el  = document.getElementById(`review-${reviewId}`);
    if (el) el.remove();
    showToast('Review deleted.');
  } catch {
    showToast('Could not delete review.');
  }
}


/* ============================================================
   TEXT-TO-SPEECH (Hands-Free Cooking Mode)
   ============================================================ */

function toggleTTS(text) {
  const btn = document.getElementById('ttsBtn');
  if (!btn) return;

  if (currentUtterance && speechSynth.speaking) {
    stopTTS();
    return;
  }

  const utterance    = new SpeechSynthesisUtterance(text);
  utterance.lang     = 'en-US';
  utterance.rate     = 0.9;

  utterance.onstart  = () => {
    btn.textContent = '⏹ Stop Reading';
    btn.classList.add('speaking');
  };
  utterance.onend    = () => {
    btn.textContent = '🔊 Read Instructions';
    btn.classList.remove('speaking');
    currentUtterance = null;
  };
  utterance.onerror  = () => {
    btn.textContent = '🔊 Read Instructions';
    btn.classList.remove('speaking');
    currentUtterance = null;
  };

  currentUtterance = utterance;
  speechSynth.speak(utterance);
}

function stopTTS() {
  if (speechSynth && speechSynth.speaking) speechSynth.cancel();
  currentUtterance = null;
}


/* ============================================================
   VOICE SEARCH (Web Speech API)
   ============================================================ */

function toggleVoice() {
  const hasSR = ('webkitSpeechRecognition' in window) || ('SpeechRecognition' in window);
  if (!hasSR) {
    showToast('Voice search not supported in this browser');
    return;
  }

  const voiceModal = document.getElementById('voiceModal');
  const micBtn     = document.getElementById('micBtn');
  if (voiceModal) voiceModal.style.display = 'flex';

  const SR       = window.SpeechRecognition || window.webkitSpeechRecognition;
  recognition    = new SR();
  recognition.lang           = 'en-US';
  recognition.continuous     = false;
  recognition.interimResults = true;

  recognition.onresult = (e) => {
    const transcript = Array.from(e.results).map(r => r[0].transcript).join('');
    const voiceText  = document.getElementById('voiceText');
    if (voiceText) voiceText.textContent = `"${transcript}"`;

    if (e.results[0].isFinal) {
      const searchInput = document.getElementById('searchInput');
      if (searchInput) searchInput.value = transcript;
      cancelVoice();

      // Submit the search form
      const form = document.getElementById('searchForm');
      if (form) form.submit();
    }
  };

  recognition.onerror  = () => { cancelVoice(); showToast('Voice recognition error. Try again.'); };
  recognition.onend    = () => { cancelVoice(); };
  recognition.start();
  if (micBtn) micBtn.classList.add('listening');
}

function cancelVoice() {
  if (recognition) {
    try { recognition.stop(); } catch (e) {}
    recognition = null;
  }
  const voiceModal = document.getElementById('voiceModal');
  const micBtn     = document.getElementById('micBtn');
  const voiceText  = document.getElementById('voiceText');
  if (voiceModal) voiceModal.style.display = 'none';
  if (micBtn)     micBtn.classList.remove('listening');
  if (voiceText)  voiceText.textContent = 'Say an ingredient or recipe name';
}


/* ============================================================
   TOAST NOTIFICATION
   ============================================================ */

function showToast(msg) {
  const toast       = document.createElement('div');
  toast.className   = 'toast';
  toast.textContent = msg;
  document.body.appendChild(toast);
  setTimeout(() => toast.remove(), 2500);
}


/* ============================================================
   ADD / EDIT RECIPE FORM HELPERS
   ============================================================ */

function addIngredient() {
  const list = document.getElementById('ingredientList');
  if (!list) return;
  const row  = document.createElement('div');
  row.className = 'ingredient-row';
  row.innerHTML = `
    <input type="text"   name="ing_name[]"  placeholder="Ingredient name" class="ing-name">
    <span class="ing-peso">₱</span>
    <input type="number" name="ing_price[]" placeholder="Price" class="ing-price" min="0">
    <button type="button" class="remove-row-btn" onclick="removeRow(this)">✕</button>`;
  list.appendChild(row);
}

function addStep() {
  const list = document.getElementById('stepList');
  if (!list) return;
  const li   = document.createElement('li');
  li.className = 'step-input-row';
  li.innerHTML = `
    <textarea name="step[]" rows="2" placeholder="Step instruction..."></textarea>
    <button type="button" class="remove-row-btn" onclick="removeRow(this.parentElement)">✕</button>`;
  list.appendChild(li);
}

function removeRow(el) {
  // el is either the remove button (for ingredient rows) or the li element (for steps)
  const row = el.closest('.ingredient-row') || el.closest('.step-input-row') || el;
  row.remove();
}

function previewImg(input, previewId) {
  const preview = document.getElementById(previewId);
  if (!preview || !input.files || !input.files[0]) return;

  const reader = new FileReader();
  reader.onload = (e) => {
    preview.src             = e.target.result;
    preview.style.display   = 'block';
    preview.style.maxHeight = '200px';
    preview.style.objectFit = 'cover';
    preview.style.borderRadius = 'var(--radius-sm)';

    // Hide placeholder text if present
    const placeholder = document.getElementById('imgPlaceholder');
    if (placeholder) placeholder.style.display = 'none';
  };
  reader.readAsDataURL(input.files[0]);
}


/* ============================================================
   UTILITY
   ============================================================ */

function escHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// Flash messages auto-hide after 4 seconds
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.flash').forEach(el => {
    setTimeout(() => {
      el.style.transition = 'opacity 0.5s';
      el.style.opacity    = '0';
      setTimeout(() => el.remove(), 500);
    }, 4000);
  });
});
