/**
 * AURA Live Gate QR Scanner & Ticket Verification Engine
 * WebCam QR Decoder, Web Audio Chime Feedback & Real-Time Check-In Verification
 */

class AuraGateScanner {
  constructor(options) {
    this.eventId = options.eventId;
    this.videoEl = document.getElementById(options.videoElementId || 'scanner-video');
    this.canvasEl = document.createElement('canvas');
    this.canvasCtx = this.canvasEl.getContext('2d');
    this.stream = null;
    this.isScanning = false;
    this.audioCtx = null;
    
    this.init();
  }

  init() {
    this.bindEvents();
    this.startCamera();
  }

  getAudioContext() {
    if (!this.audioCtx) {
      const AudioCtxClass = window.AudioContext || window.webkitAudioContext;
      if (AudioCtxClass) {
        this.audioCtx = new AudioCtxClass();
      }
    }
    if (this.audioCtx && this.audioCtx.state === 'suspended') {
      this.audioCtx.resume();
    }
    return this.audioCtx;
  }

  playAudioCue(isSuccess) {
    try {
      const ctx = this.getAudioContext();
      if (!ctx) return;

      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.connect(gain);
      gain.connect(ctx.destination);

      if (isSuccess) {
        // High-pitched double chime (880Hz -> 1320Hz)
        osc.frequency.setValueAtTime(880, ctx.currentTime);
        osc.frequency.exponentialRampToValueAtTime(1320, ctx.currentTime + 0.15);
        gain.gain.setValueAtTime(0.25, ctx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.01, ctx.currentTime + 0.35);
        osc.start(ctx.currentTime);
        osc.stop(ctx.currentTime + 0.35);
      } else {
        // Low buzz (180Hz)
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(180, ctx.currentTime);
        gain.gain.setValueAtTime(0.3, ctx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.01, ctx.currentTime + 0.4);
        osc.start(ctx.currentTime);
        osc.stop(ctx.currentTime + 0.4);
      }
    } catch (e) {
      console.warn('Audio feedback error:', e);
    }
  }

  async startCamera() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      this.showStatusCard('Camera Unsupported', 'Browser does not allow camera access. Please use manual token input.', 'warning');
      return;
    }

    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment', width: { ideal: 1280 }, height: { ideal: 720 } }
      });
      if (this.videoEl) {
        this.videoEl.srcObject = this.stream;
        this.videoEl.setAttribute('playsinline', true);
        await this.videoEl.play();
        this.isScanning = true;
      }
    } catch (err) {
      console.warn('Camera access denied or unavailable:', err);
      const camMsg = document.getElementById('camera-status-msg');
      if (camMsg) {
        camMsg.textContent = 'Camera offline / permissions denied. Use manual code validator below.';
      }
    }
  }

  bindEvents() {
    // Manual Input Form
    const manualForm = document.getElementById('manual-verify-form');
    if (manualForm) {
      manualForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const codeInput = document.getElementById('manual-ticket-code');
        if (!codeInput) return;
        const code = codeInput.value.trim();
        if (!code) return;

        await this.verifyTicket(code);
        codeInput.value = '';
      });
    }
  }

  async verifyTicket(rawCode) {
    try {
      const csrfToken = getCookie('csrftoken');
      const response = await fetch(`/organizer/events/${this.eventId}/api/verify-ticket/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken,
          'X-Requested-With': 'XMLHttpRequest'
        },
        body: JSON.stringify({ qr_code: rawCode })
      });

      const data = await response.json();
      this.renderScanResult(data);

      if (data.status === 'success') {
        this.playAudioCue(true);
        this.updateStats(data.stats);
        this.prependRecentCheckin(data.ticket);
      } else {
        this.playAudioCue(false);
      }
    } catch (err) {
      console.error('Verification error:', err);
      this.showStatusCard('Network Error', 'Could not reach verification server.', 'danger');
      this.playAudioCue(false);
    }
  }

  renderScanResult(data) {
    const card = document.getElementById('scan-result-card');
    if (!card) return;

    card.className = `scan-result-card show alert alert-${data.alert_type || 'info'}`;
    
    let html = `
      <div style="display: flex; align-items: flex-start; justify-content: space-between; width: 100%;">
        <div>
          <h4 style="margin-bottom: 0.25rem; font-weight: 800;">${data.title}</h4>
          <p style="margin-bottom: 0.5rem;">${data.message}</p>
    `;

    if (data.ticket) {
      html += `
        <div style="background: rgba(0, 0, 0, 0.2); padding: 0.75rem 1rem; border-radius: var(--radius-sm); font-size: 0.85rem; display: grid; grid-template-columns: 1fr 1fr; gap: 0.5rem;">
          <div><b>Attendee:</b> ${data.ticket.attendee}</div>
          <div><b>Ticket ID:</b> #${data.ticket.id}</div>
          <div><b>Seat:</b> ${data.ticket.seat}</div>
          <div><b>Tier:</b> ${data.ticket.tier}</div>
        </div>
      `;
    }

    html += `
        </div>
      </div>
    `;

    card.innerHTML = html;
  }

  showStatusCard(title, message, alertType) {
    this.renderScanResult({ title, message, alert_type: alertType });
  }

  updateStats(stats) {
    if (!stats) return;
    const countEl = document.getElementById('stat-checked-in-count');
    const percentEl = document.getElementById('stat-checked-in-percent');
    const progressEl = document.getElementById('stat-progress-bar');

    if (countEl) countEl.textContent = stats.checked_in;
    if (percentEl) percentEl.textContent = `${stats.percentage}%`;
    if (progressEl) progressEl.style.width = `${stats.percentage}%`;
  }

  prependRecentCheckin(ticket) {
    const tableBody = document.getElementById('recent-checkins-body');
    if (!tableBody || !ticket) return;

    const row = document.createElement('tr');
    row.style.animation = 'fadeInDown 0.3s ease';
    row.innerHTML = `
      <td><b>#${ticket.id}</b></td>
      <td>${ticket.attendee}</td>
      <td><span class="badge badge-vip">${ticket.tier}</span></td>
      <td><b>${ticket.seat}</b></td>
      <td><span class="badge badge-standard">Admitted</span></td>
      <td>${ticket.check_in_time}</td>
    `;
    tableBody.insertBefore(row, tableBody.firstChild);
  }
}

window.AuraGateScanner = AuraGateScanner;
