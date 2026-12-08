/**
 * AURA Spatial Seat Map & Booking Engine
 * Per-event independent seat inventory, full-row selection, atomic locking, real-time polling & instant booking
 */

class AuraSeatMapEngine {
  constructor(options) {
    this.eventSlug = options.eventSlug;
    this.containerId = options.containerId || 'seatmap-root';
    this.seats = [];
    this.tiers = [];
    this.selectedSeatIds = new Set((options.initialSelectedIds || []).map(Number));
    this.holdTimer = null;
    this.holdExpiresAt = null;
    this.pollInterval = null;
    this.scale = 1;
    this.is2DMode = false;
    this.isBookingInProgress = false;
    
    this.init();
  }

  async init() {
    this.bindControls();
    await this.fetchMapData();
    this.render();
    if (this.selectedSeatIds.size > 0) {
      this.syncHoldToServer();
    }
    this.startPolling();
  }

  bindControls() {
    // 3D / 2D Toggle
    const toggleBtn = document.getElementById('btn-toggle-perspective');
    if (toggleBtn) {
      toggleBtn.addEventListener('click', () => {
        this.is2DMode = !this.is2DMode;
        const plane = document.getElementById('spatial-stage-plane');
        if (plane) {
          plane.classList.toggle('mode-2d', this.is2DMode);
        }
        toggleBtn.innerHTML = this.is2DMode ? '<span>3D View</span>' : '<span>2D View</span>';
      });
    }

    // Zoom Controls
    const zoomInBtn = document.getElementById('btn-zoom-in');
    const zoomOutBtn = document.getElementById('btn-zoom-out');
    const resetBtn = document.getElementById('btn-reset-view');
    const plane = document.getElementById('spatial-stage-plane');

    if (zoomInBtn && plane) {
      zoomInBtn.addEventListener('click', () => {
        this.scale = Math.min(this.scale + 0.15, 1.6);
        this.updateTransform();
      });
    }

    if (zoomOutBtn && plane) {
      zoomOutBtn.addEventListener('click', () => {
        this.scale = Math.max(this.scale - 0.15, 0.6);
        this.updateTransform();
      });
    }

    if (resetBtn && plane) {
      resetBtn.addEventListener('click', () => {
        this.scale = 1;
        this.is2DMode = false;
        plane.classList.remove('mode-2d');
        if (toggleBtn) toggleBtn.innerHTML = '<span>2D View</span>';
        this.updateTransform();
      });
    }

    // Recommendation Button
    const recommendBtn = document.getElementById('btn-recommend-seats');
    if (recommendBtn) {
      recommendBtn.addEventListener('click', () => this.triggerRecommendation(2));
    }

    // Instant Booking Button
    const bookBtn = document.getElementById('btn-instant-book');
    if (bookBtn) {
      bookBtn.addEventListener('click', () => this.executeInstantBooking());
    }

    // Modal Close Button
    const closeModalBtn = document.getElementById('btn-close-confirm-modal');
    if (closeModalBtn) {
      closeModalBtn.addEventListener('click', () => {
        const modal = document.getElementById('bookingConfirmationModal');
        if (modal) modal.style.display = 'none';
      });
    }

    // Container-level Event Delegation for Seat Selection (guarantees 100% click hit-testing)
    const container = document.getElementById(this.containerId);
    if (container && !container._seatDelegationBound) {
      container._seatDelegationBound = true;
      container.addEventListener('click', (e) => {
        const seatNode = e.target.closest('.seat-node');
        if (!seatNode) return;
        const seatId = seatNode.getAttribute('data-seat-id');
        if (seatId) {
          this.toggleSeatSelection(seatId);
        }
      });
    }
  }

  updateTransform() {
    const plane = document.getElementById('spatial-stage-plane');
    if (!plane) return;
    plane.style.transform = `scale(${this.scale})`;
  }

  async fetchMapData() {
    try {
      const res = await fetch(`/seating/api/event/${this.eventSlug}/map/`);
      const data = await res.json();
      if (data.status === 'success') {
        this.seats = data.seats || [];
        this.tiers = data.tiers || [];
        if (data.my_held_seat_ids) {
          data.my_held_seat_ids.forEach(id => this.selectedSeatIds.add(Number(id)));
        }
      }
    } catch (err) {
      console.error('Failed to load seat map data:', err);
    }
  }

  startPolling() {
    if (this.pollInterval) clearInterval(this.pollInterval);
    // Poll every 2.5 seconds to sync freshly booked seats in real-time from database
    this.pollInterval = setInterval(async () => {
      try {
        const res = await fetch(`/seating/api/event/${this.eventSlug}/map/`);
        const data = await res.json();
        if (data.status === 'success' && data.seats) {
          this.seats = data.seats;
          this.syncLiveSeatNodes();
        }
      } catch (err) {
        console.warn('Real-time seat poll skipped:', err);
      }
    }, 2500);
  }

  getNodeForSeat(s) {
    if (!s) return null;
    const seatId = typeof s === 'object' ? s.id : s;
    const domId = typeof s === 'object' ? s.dom_id : null;
    return (domId ? document.getElementById(domId) : null) ||
           document.getElementById(`seat-${seatId}`) ||
           document.querySelector(`[data-seat-id="${seatId}"]`);
  }

  syncLiveSeatNodes() {
    this.seats.forEach(s => {
      const seatNode = this.getNodeForSeat(s);
      if (!seatNode) return;

      const numId = Number(s.id);
      const isSelectedByMe = this.selectedSeatIds.has(numId);
      
      if (s.status === 'BOOKED') {
        seatNode.className = 'seat-node seat-booked';
        if (isSelectedByMe) {
          this.selectedSeatIds.delete(numId);
          this.updateSidebar();
          this.notify(`Seat ${s.code} was just booked by another user.`, 'warning');
        }
      } else if (isSelectedByMe) {
        seatNode.className = 'seat-node seat-selected';
      } else {
        seatNode.className = 'seat-node seat-available';
      }

      if (s.is_accessible) {
        seatNode.classList.add('seat-accessible');
      }

      // Live tooltip update
      const tooltip = seatNode.querySelector('.seat-tooltip');
      if (tooltip) {
        const statusText = (s.status === 'BOOKED') ? '🔴 Booked' : (isSelectedByMe ? '🔵 Selected' : '🟢 Available');
        tooltip.innerHTML = `
          <div><b>Row ${s.row}, Seat ${s.number} (${s.code})</b></div>
          <div style="color: ${s.color || '#10B981'}; font-weight: 700;">${s.tier_name} • $${Number(s.price).toFixed(2)}</div>
          <div style="font-size: 0.7rem; margin-top: 2px;">${statusText}</div>
        `;
      }
    });
  }

  render() {
    const rowsContainer = document.getElementById('seat-rows-container') ||
                          document.getElementById('seatmap-root') ||
                          document.getElementById(this.containerId);
    if (!rowsContainer) return;

    rowsContainer.innerHTML = '';

    // Group seats by row
    const rowsMap = new Map();
    this.seats.forEach(s => {
      if (!rowsMap.has(s.row)) {
        rowsMap.set(s.row, []);
      }
      rowsMap.get(s.row).push(s);
    });

    let rowIndex = 0;

    rowsMap.forEach((rowSeats, rowLabel) => {
      const rowEl = document.createElement('div');
      rowEl.className = 'seat-row';
      rowEl.setAttribute('data-row-label', rowLabel);

      // Left Row Label
      const leftLabel = document.createElement('div');
      leftLabel.className = 'row-label';
      leftLabel.textContent = rowLabel;
      rowEl.appendChild(leftLabel);

      // Seats Group
      const seatsGroup = document.createElement('div');
      seatsGroup.className = 'row-seats-group';

      rowSeats.sort((a, b) => Number(a.number) - Number(b.number));
      const halfCount = Math.floor(rowSeats.length / 2);

      rowSeats.forEach((seat, idx) => {
        // Aisle gap in the middle
        if (idx === halfCount && rowSeats.length > 6) {
          const aisle = document.createElement('div');
          aisle.className = 'seat-aisle-gap';
          seatsGroup.appendChild(aisle);
        }

        const numId = Number(seat.id);
        const seatNode = document.createElement('div');
        seatNode.className = 'seat-node';
        seatNode.id = seat.dom_id || `seat-${seat.id}`;
        seatNode.setAttribute('data-seat-id', seat.id);
        seatNode.setAttribute('data-seat-code', seat.code);
        seatNode.setAttribute('data-event-id', seat.event_id || '');
        seatNode.textContent = seat.number;

        if (this.selectedSeatIds.has(numId)) {
          seatNode.classList.add('seat-selected');
        } else if (seat.status === 'BOOKED') {
          seatNode.classList.add('seat-booked');
        } else {
          seatNode.classList.add('seat-available');
        }

        if (seat.is_accessible) {
          seatNode.classList.add('seat-accessible');
        }

        // Tooltip
        const tooltip = document.createElement('div');
        tooltip.className = 'seat-tooltip';
        const statusText = (seat.status === 'BOOKED') ? '🔴 Booked' : (this.selectedSeatIds.has(numId) ? '🔵 Selected' : '🟢 Available');
        tooltip.innerHTML = `
          <div><b>Row ${seat.row}, Seat ${seat.number} (${seat.code})</b></div>
          <div style="color: ${seat.color || '#10B981'}; font-weight: 700;">${seat.tier_name} • $${Number(seat.price).toFixed(2)}</div>
          <div style="font-size: 0.7rem; margin-top: 2px;">${statusText}</div>
        `;
        seatNode.appendChild(tooltip);

        seatsGroup.appendChild(seatNode);
      });

      rowEl.appendChild(seatsGroup);

      // Right Row Label
      const rightLabel = document.createElement('div');
      rightLabel.className = 'row-label';
      rightLabel.textContent = rowLabel;
      rowEl.appendChild(rightLabel);

      rowsContainer.appendChild(rowEl);
      rowIndex++;
    });

    this.updateSidebar();
  }

  toggleSeatSelection(seatOrId) {
    const numId = typeof seatOrId === 'object' ? Number(seatOrId.id) : Number(seatOrId);
    const seat = this.seats.find(s => Number(s.id) === numId) || (typeof seatOrId === 'object' ? seatOrId : null);
    if (!seat) return;

    // 🔴 RED = ALREADY BOOKED: DO NOTHING, Show error message
    if (seat.status === 'BOOKED') {
      this.notify('This seat is already booked.', 'error');
      return;
    }

    const seatNode = this.getNodeForSeat(seat);

    // 🔵 BLUE -> 🟢 GREEN (Deselect)
    if (this.selectedSeatIds.has(numId)) {
      this.selectedSeatIds.delete(numId);
      if (seatNode) {
        seatNode.classList.remove('seat-selected');
        seatNode.classList.add('seat-available');
      }
    } else {
      // 🟢 GREEN -> 🔵 BLUE (Select)
      this.selectedSeatIds.add(numId);
      if (seatNode) {
        seatNode.classList.remove('seat-available');
        seatNode.classList.add('seat-selected');
      }
    }

    this.updateSidebar();
    this.syncHoldToServer();
  }

  async syncHoldToServer() {
    const seatIds = Array.from(this.selectedSeatIds).map(Number);
    try {
      const csrfToken = this.getCsrfToken();
      const res = await fetch(`/seating/api/event/${this.eventSlug}/hold/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken,
          'X-Requested-With': 'XMLHttpRequest'
        },
        body: JSON.stringify({ seat_ids: seatIds })
      });

      const data = await res.json();
      if (data.status === 'success') {
        if (seatIds.length > 0) {
          this.startHoldTimer(data.hold_expires_in_seconds || 600);
        } else {
          this.clearHoldTimer();
        }
      } else if (data.status === 'error') {
        this.notify(data.message, 'error');
        // Refresh map to sync real database state
        await this.fetchMapData();
        this.render();
      }
    } catch (err) {
      console.error('Hold sync error:', err);
    }
  }

  startHoldTimer(seconds) {
    this.clearHoldTimer();
    this.holdExpiresAt = Date.now() + (seconds * 1000);

    const timerBox = document.getElementById('hold-timer-box') || document.getElementById('hold-timer-container');
    const timerDigits = document.getElementById('hold-timer-digits');
    if (timerBox) {
      timerBox.style.display = 'flex';
      timerBox.classList.add('active');
    }

    const updateTimer = () => {
      const diff = Math.max(0, Math.floor((this.holdExpiresAt - Date.now()) / 1000));
      const mins = Math.floor(diff / 60);
      const secs = diff % 60;
      if (timerDigits) {
        timerDigits.textContent = `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
      }
      if (diff <= 0) {
        this.clearHoldTimer();
        this.notify('Your temporary seat hold has expired. Please reselect your seats.', 'warning');
        this.selectedSeatIds.clear();
        this.fetchMapData().then(() => this.render());
      }
    };

    updateTimer();
    this.holdTimer = setInterval(updateTimer, 1000);
  }

  clearHoldTimer() {
    if (this.holdTimer) {
      clearInterval(this.holdTimer);
      this.holdTimer = null;
    }
    const timerBox = document.getElementById('hold-timer-box') || document.getElementById('hold-timer-container');
    if (timerBox) {
      timerBox.style.display = 'none';
      timerBox.classList.remove('active');
    }
  }

  updateSidebar() {
    const scrollContainer = document.getElementById('selected-seats-scroll') || document.getElementById('selected-seats-list');
    const instantBookBtn = document.getElementById('btn-instant-book');
    const checkoutBtn = document.getElementById('btn-proceed-checkout');
    const seatsTextEl = document.getElementById('summary-seats-text');
    const seatsNumEl = document.getElementById('summary-seats-num');
    const subtotalEl = document.getElementById('summary-subtotal');
    const feeEl = document.getElementById('summary-fee');
    const totalEl = document.getElementById('summary-total') || document.getElementById('summary-total-price');
    const countBadge = document.getElementById('summary-seat-count');

    const count = this.selectedSeatIds.size;
    if (countBadge) {
      countBadge.textContent = `${count} ${count === 1 ? 'Seat' : 'Seats'}`;
    }
    if (seatsNumEl) {
      seatsNumEl.textContent = count;
    }

    if (!scrollContainer) return;

    if (count === 0) {
      if (seatsTextEl) seatsTextEl.textContent = 'None';
      scrollContainer.innerHTML = `
        <div class="empty-selection-placeholder" style="text-align: center; padding: 1.5rem 0.5rem; color: var(--text-muted);">
          <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" style="margin: 0 auto 0.5rem auto; display: block; opacity: 0.5;">
            <path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"></path>
            <circle cx="12" cy="7" r="4"></circle>
          </svg>
          <p style="font-size: 0.85rem;">Click on any available green seat on the stage to select.</p>
        </div>
      `;
      if (instantBookBtn) {
        instantBookBtn.classList.add('disabled');
        instantBookBtn.setAttribute('aria-disabled', 'true');
        instantBookBtn.innerHTML = `
          <span>BOOK NOW</span>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <polyline points="20 6 9 17 4 12"></polyline>
          </svg>
        `;
      }
      if (checkoutBtn) {
        checkoutBtn.classList.add('disabled', 'opacity-50', 'pointer-events-none');
        checkoutBtn.setAttribute('aria-disabled', 'true');
      }
      if (subtotalEl) subtotalEl.textContent = '$0.00';
      if (feeEl) feeEl.textContent = '$0.00';
      if (totalEl) totalEl.textContent = '$0.00';
      return;
    }

    scrollContainer.innerHTML = '';
    let subtotal = 0;
    const selectedSeatCodes = [];

    this.selectedSeatIds.forEach(id => {
      const numId = Number(id);
      const seat = this.seats.find(s => Number(s.id) === numId);
      if (!seat) return;

      subtotal += Number(seat.price);
      selectedSeatCodes.push(seat.code);

      const item = document.createElement('div');
      item.className = 'selected-seat-item';
      item.style.cssText = 'display: flex; align-items: center; justify-content: space-between; padding: 0.6rem 0.8rem; background: var(--bg-surface-elevated, rgba(255,255,255,0.04)); border: 1px solid var(--border-subtle, rgba(255,255,255,0.08)); border-radius: 8px; margin-bottom: 0.5rem;';
      item.innerHTML = `
        <div style="display: flex; align-items: center; gap: 0.6rem;">
          <div style="width: 10px; height: 10px; border-radius: 50%; background: #3B82F6;"></div>
          <div>
            <div style="font-weight: 700; font-size: 0.9rem; color: #FFFFFF;">Row ${seat.row} — Seat ${seat.number} (${seat.code})</div>
            <div style="font-size: 0.75rem; color: var(--text-muted, #94A3B8);">${seat.tier_name}</div>
          </div>
        </div>
        <div style="display: flex; align-items: center; gap: 0.75rem;">
          <span style="font-weight: 700; font-size: 0.9rem; color: #FFFFFF;">$${Number(seat.price).toFixed(2)}</span>
          <button class="seat-item-remove-btn" title="Deselect Seat" style="background: transparent; border: none; color: #EF4444; cursor: pointer; font-size: 1rem; padding: 0 4px;">✕</button>
        </div>
      `;

      item.querySelector('.seat-item-remove-btn').addEventListener('click', () => {
        this.toggleSeatSelection(seat);
      });

      scrollContainer.appendChild(item);
    });

    if (seatsTextEl) {
      seatsTextEl.textContent = selectedSeatCodes.join(', ');
    }

    const fee = count * 2.50;
    const total = subtotal + fee;

    if (subtotalEl) subtotalEl.textContent = `$${subtotal.toFixed(2)}`;
    if (feeEl) feeEl.textContent = `$${fee.toFixed(2)}`;
    if (totalEl) totalEl.textContent = `$${total.toFixed(2)}`;

    if (instantBookBtn) {
      instantBookBtn.classList.remove('disabled');
      instantBookBtn.removeAttribute('aria-disabled');
      instantBookBtn.innerHTML = `
        <span>BOOK NOW (${count} ${count === 1 ? 'Seat' : 'Seats'} • $${total.toFixed(2)})</span>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <polyline points="20 6 9 17 4 12"></polyline>
        </svg>
      `;
    }

    if (checkoutBtn) {
      checkoutBtn.classList.remove('disabled', 'opacity-50', 'pointer-events-none');
      checkoutBtn.removeAttribute('aria-disabled');
    }
  }

  async executeInstantBooking() {
    if (this.isBookingInProgress) return;
    if (this.selectedSeatIds.size === 0) {
      this.notify('Please select at least one seat to book.', 'warning');
      return;
    }

    const seatIds = Array.from(this.selectedSeatIds).map(Number);
    this.isBookingInProgress = true;

    const bookBtn = document.getElementById('btn-instant-book');
    if (bookBtn) {
      bookBtn.innerHTML = `<span>Confirming in Database...</span>`;
      bookBtn.classList.add('disabled');
    }

    try {
      const csrfToken = this.getCsrfToken();
      const res = await fetch(`/seating/api/event/${this.eventSlug}/book/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken,
          'X-Requested-With': 'XMLHttpRequest'
        },
        body: JSON.stringify({ seat_ids: seatIds })
      });

      const data = await res.json();

      if (res.status === 401 && data.auth_required) {
        // Redirect to login if user is not authenticated
        window.location.href = data.redirect_url || `/users/login/?next=/seating/event/${this.eventSlug}/`;
        return;
      }

      if (data.status === 'success') {
        // 1. Mark seats as BOOKED in memory
        seatIds.forEach(id => {
          const seat = this.seats.find(s => Number(s.id) === Number(id));
          if (seat) {
            seat.status = 'BOOKED';
          }
        });

        // 2. Clear selections & hold timer
        this.selectedSeatIds.clear();
        this.clearHoldTimer();

        // 3. Render updated seat map: booked seats turn 🔴 RED
        this.render();

        // 4. Show Booking Confirmation Modal
        const modal = document.getElementById('bookingConfirmationModal');
        const confirmEvent = document.getElementById('confirm-modal-event');
        const confirmSeats = document.getElementById('confirm-modal-seats');
        const confirmId = document.getElementById('confirm-modal-id');
        const confirmTotal = document.getElementById('confirm-modal-total');
        const confirmLink = document.getElementById('confirm-modal-link');

        if (confirmEvent) confirmEvent.textContent = data.event_title || 'Event Booking';
        if (confirmSeats) confirmSeats.textContent = (data.seats || []).join(', ');
        if (confirmId) confirmId.textContent = `#${data.booking_reference}`;
        if (confirmTotal) confirmTotal.textContent = `$${parseFloat(data.total_amount).toFixed(2)}`;
        if (confirmLink && data.confirmation_url) confirmLink.href = data.confirmation_url;

        if (modal) {
          modal.style.display = 'flex';
        }

        this.notify('🎉 Booking Confirmed! Your tickets are saved in the database.', 'success');
      } else {
        // Collision / Double Booking / Error
        this.notify(data.message || 'Booking failed. One or more seats may have been booked.', 'error');
        // Re-sync seat map from DB
        await this.fetchMapData();
        this.render();
      }
    } catch (err) {
      console.error('Booking execution error:', err);
      this.notify('An unexpected error occurred while booking. Please try again.', 'error');
      await this.fetchMapData();
      this.render();
    } finally {
      this.isBookingInProgress = false;
      this.updateSidebar();
    }
  }

  async triggerRecommendation(count = 2) {
    try {
      const res = await fetch(`/seating/api/event/${this.eventSlug}/recommend/?count=${count}`);
      const data = await res.json();
      if (data.status === 'success' && data.recommended_seat_ids.length > 0) {
        this.selectedSeatIds.clear();
        data.recommended_seat_ids.forEach(id => this.selectedSeatIds.add(Number(id)));
        this.render();
        this.syncHoldToServer();
        this.notify(`Selected ${data.recommended_seat_ids.length} best contiguous seats for optimal acoustics!`, 'success');
      } else {
        this.notify('No contiguous seats available for recommendation.', 'warning');
      }
    } catch (err) {
      console.error('Recommendation error:', err);
    }
  }

  notify(message, type = 'info') {
    if (typeof showToast === 'function') {
      showToast(message, type);
    } else {
      let toast = document.getElementById('aura-inline-toast');
      if (!toast) {
        toast = document.createElement('div');
        toast.id = 'aura-inline-toast';
        toast.style.cssText = 'position: fixed; bottom: 2rem; right: 2rem; padding: 1rem 1.5rem; border-radius: 12px; z-index: 9999; font-weight: 700; font-size: 0.9rem; box-shadow: 0 20px 25px -5px rgba(0,0,0,0.5); transition: all 0.3s ease;';
        document.body.appendChild(toast);
      }
      toast.style.background = type === 'error' ? '#EF4444' : (type === 'success' ? '#10B981' : '#F59E0B');
      toast.style.color = '#FFFFFF';
      toast.textContent = message;
      toast.style.display = 'block';
      toast.style.opacity = '1';
      setTimeout(() => {
        toast.style.opacity = '0';
        setTimeout(() => { toast.style.display = 'none'; }, 300);
      }, 4000);
    }
  }

  getCsrfToken() {
    if (window.CSRF_TOKEN) return window.CSRF_TOKEN;
    const input = document.querySelector('input[name=csrfmiddlewaretoken]');
    if (input && input.value) return input.value;
    return this.getCookie('csrftoken') || '';
  }

  getCookie(name) {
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
}

// Global hook
window.AuraSeatMapEngine = AuraSeatMapEngine;
