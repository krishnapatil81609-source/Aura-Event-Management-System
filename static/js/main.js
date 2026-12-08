/**
 * AURA Core Frontend Script
 * 3D Physics Card Tilt, Dynamic Toast Engine, AJAX Bookmarks, Modals
 */

document.addEventListener('DOMContentLoaded', () => {
  initCard3DTilt();
  initDropdowns();
  initBookmarkButtons();
  initAutoDismissAlerts();
  initNewsletterForm();
  initAnimatedCounters();
  initCategoryColorTags();
});

/* ==========================================================================
   3D Card Physics Tilt
   ========================================================================== */
function initCard3DTilt() {
  const cards = document.querySelectorAll('.tilt-card-wrapper');

  cards.forEach(card => {
    const inner = card.querySelector('.event-card');
    if (!inner) return;

    let bounds;
    function updateBounds() {
      bounds = card.getBoundingClientRect();
    }

    card.addEventListener('mouseenter', () => {
      updateBounds();
      inner.style.transition = 'transform 0.1s ease-out, box-shadow 0.2s ease-out';
    });

    card.addEventListener('mousemove', (e) => {
      if (!bounds) updateBounds();
      const mouseX = e.clientX - bounds.left;
      const mouseY = e.clientY - bounds.top;
      
      const leftX = mouseX - bounds.width / 2;
      const topY = mouseY - bounds.height / 2;
      
      // Subtle tilt max 8 degrees
      const rotX = (topY / (bounds.height / 2)) * -6;
      const rotY = (leftX / (bounds.width / 2)) * 6;

      inner.style.transform = `perspective(1000px) rotateX(${rotX}deg) rotateY(${rotY}deg) translateY(-4px)`;
    });

    card.addEventListener('mouseleave', () => {
      inner.style.transition = 'transform 0.5s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.5s ease';
      inner.style.transform = 'perspective(1000px) rotateX(0deg) rotateY(0deg) translateY(0)';
    });
  });
}

/* ==========================================================================
   User Navigation Dropdown
   ========================================================================== */
function initDropdowns() {
  const userBtn = document.getElementById('user-menu-btn');
  const userMenu = document.getElementById('user-dropdown-menu');

  if (userBtn && userMenu) {
    userBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      userMenu.classList.toggle('show');
    });

    document.addEventListener('click', (e) => {
      if (!userMenu.contains(e.target) && !userBtn.contains(e.target)) {
        userMenu.classList.remove('show');
      }
    });
  }
}

/* ==========================================================================
   Bookmark / Favorite AJAX Toggle
   ========================================================================== */
function initBookmarkButtons() {
  document.querySelectorAll('.js-bookmark-btn').forEach(btn => {
    btn.addEventListener('click', async (e) => {
      e.preventDefault();
      e.stopPropagation();

      const eventId = btn.getAttribute('data-event-id');
      if (!eventId) return;

      try {
        const csrfToken = getCookie('csrftoken');
        const response = await fetch(`/events/api/${eventId}/bookmark/`, {
          method: 'POST',
          headers: {
            'X-CSRFToken': csrfToken,
            'Content-Type': 'application/json',
            'X-Requested-With': 'XMLHttpRequest'
          }
        });

        if (response.status === 403 || response.redirected) {
          window.location.href = '/users/login/?next=' + encodeURIComponent(window.location.pathname);
          return;
        }

        const data = await response.json();
        if (data.status === 'success') {
          if (data.bookmarked) {
            btn.classList.add('bookmarked');
            btn.innerHTML = `
              <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="2">
                <path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"></path>
              </svg>
            `;
          } else {
            btn.classList.remove('bookmarked');
            btn.innerHTML = `
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"></path>
              </svg>
            `;
          }
          showToast(data.message, 'success');
        }
      } catch (err) {
        console.error('Bookmark error:', err);
      }
    });
  });
}

/* ==========================================================================
   Newsletter Subscription AJAX Form
   ========================================================================== */
function initNewsletterForm() {
  const form = document.getElementById('newsletter-form');
  if (form) {
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const input = form.querySelector('input[name="email"]');
      const email = input.value.trim();
      if (!email) return;

      const formData = new FormData(form);
      try {
        const response = await fetch(form.action, {
          method: 'POST',
          body: formData,
          headers: {
            'X-Requested-With': 'XMLHttpRequest'
          }
        });
        const data = await response.json();
        if (data.status === 'success') {
          showToast(data.message, 'success');
          input.value = '';
        } else {
          showToast(data.message || 'Subscription failed', 'error');
        }
      } catch (err) {
        showToast('Thank you for subscribing!', 'success');
        input.value = '';
      }
    });
  }
}

/* ==========================================================================
   Toast Notification Generator
   ========================================================================== */
function showToast(message, type = 'info') {
  let container = document.getElementById('toast-container');
  if (!container) {
    container = document.createElement('div');
    container.id = 'toast-container';
    container.className = 'toast-container';
    document.body.appendChild(container);
  }

  const toast = document.createElement('div');
  toast.className = `alert alert-${type}`;
  
  const icon = type === 'success' ? '✓' : type === 'error' ? '✕' : 'ℹ';
  toast.innerHTML = `
    <span style="font-weight: 800;">${icon}</span>
    <span>${message}</span>
  `;

  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateX(20px)';
    toast.style.transition = 'all 0.3s ease';
    setTimeout(() => toast.remove(), 300);
  }, 4000);
}

/* Auto Dismiss Alerts */
function initAutoDismissAlerts() {
  const alerts = document.querySelectorAll('.alert-auto-dismiss');
  alerts.forEach(alert => {
    setTimeout(() => {
      alert.style.opacity = '0';
      alert.style.transition = 'opacity 0.4s ease';
      setTimeout(() => alert.remove(), 400);
    }, 5000);
  });
}

/* CSRF Cookie Helper */
function getCookie(name) {
  let cookieValue = null;
  if (document.cookie && document.cookie !== '') {
    const cookies = document.cookie.split(';');
    for (let i = 0; i < cookies.length; i++) {
      const cookie = cookies[i].trim();
      if (cookie.substring(0, name.length + 1) === (name + '=')) {
        cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
        break;
      }
    }
  }
  return cookieValue;
}

/* ==========================================================================
   Animated Numeric Roll-up Counters
   ========================================================================== */
function initAnimatedCounters() {
  const counters = document.querySelectorAll('[data-counter]');
  if (!counters.length) return;

  const observer = new IntersectionObserver((entries) => {
    entries.forEach(entry => {
      if (entry.isIntersecting) {
        const el = entry.target;
        const target = parseFloat(el.getAttribute('data-counter')) || 0;
        const isDecimal = el.getAttribute('data-decimal') === 'true';
        const duration = 1500; // ms
        const startTime = performance.now();

        function updateCounter(currentTime) {
          const elapsed = currentTime - startTime;
          const progress = Math.min(elapsed / duration, 1);
          // Ease-out cubic
          const easeOut = 1 - Math.pow(1 - progress, 3);
          const currentVal = easeOut * target;

          if (isDecimal) {
            el.textContent = currentVal.toFixed(1);
          } else {
            el.textContent = Math.floor(currentVal).toLocaleString();
          }

          if (progress < 1) {
            requestAnimationFrame(updateCounter);
          } else {
            if (isDecimal) {
              el.textContent = target.toFixed(1);
            } else {
              el.textContent = target.toLocaleString();
            }
          }
        }

        requestAnimationFrame(updateCounter);
        observer.unobserve(el);
      }
    });
  }, { threshold: 0.2 });

  counters.forEach(c => observer.observe(c));
}

/* ==========================================================================
   Category Color Tags Renderer (data-cat-color)
   ========================================================================== */
function initCategoryColorTags() {
  document.querySelectorAll('[data-cat-color]').forEach(el => {
    const col = el.getAttribute('data-cat-color');
    if (col && col.trim()) {
      el.style.color = col;
      el.style.borderColor = col + '40';
    }
  });
}



