document.addEventListener("DOMContentLoaded", () => {
  if (window.lucide) lucide.createIcons();

  document.querySelectorAll(".password-toggle").forEach(button => {
    button.addEventListener("click", () => {
      const input = document.querySelector(button.getAttribute("aria-controls"));
      if (!input) return;
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      button.setAttribute("aria-label", showing ? "Show password" : "Hide password");
      button.innerHTML = `<i data-lucide="${showing ? "eye" : "eye-off"}"></i>`;
      if (window.lucide) lucide.createIcons();
    });
  });

  const savedTheme = localStorage.getItem("eventsync-theme");
  if (savedTheme) document.body.dataset.theme = savedTheme;
  document.querySelectorAll(".theme-toggle").forEach(button => button.addEventListener("click", () => {
    const theme = document.body.dataset.theme === "light" ? "dark" : "light";
    document.body.dataset.theme = theme;
    localStorage.setItem("eventsync-theme", theme);
  }));

  if (window.gsap) {
    gsap.to(".reveal", {opacity:1,y:0,duration:.8,stagger:.12,ease:"power3.out",from:{opacity:0,y:24}});
  }
  document.querySelectorAll("[data-count]").forEach(el => {
    const target = Number(el.dataset.count || 0);
    if (!window.gsap) { el.textContent = target; return; }
    const state = {value:0};
    gsap.to(state,{value:target,duration:1.2,ease:"power2.out",onUpdate(){el.textContent=Math.round(state.value)}});
  });

  const manualForm = document.querySelector("#manual-checkin");
  const result = document.querySelector("#scan-result");
  let idempotencyKey = window.crypto?.randomUUID?.() || `qr-${Date.now()}-${Math.random()}`;

  async function submitCheckin(token) {
    if (!manualForm || submitCheckin.inFlight) return;
    const eventId = Number(manualForm.querySelector("#event_id")?.value);
    const sessionId = Number(manualForm.querySelector("#session_id")?.value);
    if (!eventId) {
      if (result) { result.className = "scan-result error"; result.textContent = "Select an event before check-in."; }
      return;
    }
    if (!sessionId) {
      if (result) { result.className = "scan-result error"; result.textContent = "Select a session before check-in."; }
      return;
    }
    submitCheckin.inFlight = true;
    if (result) { result.className = "scan-result"; result.textContent = "Verifying QR ticket..."; }
    try {
      const response = await fetch("/api/checkin/verify", {
        method:"POST",
        headers:{
          "Content-Type":"application/json",
          "X-CSRFToken":manualForm.querySelector("[name=csrf_token]").value
        },
        body:JSON.stringify({token,event_id:eventId,session_id:sessionId,idempotency_key:idempotencyKey})
      });
      const data = await response.json();
      const messages = {
        INVALID_TOKEN:"Invalid QR Token",
        TOKEN_EXPIRED:"QR Ticket Expired",
        TOKEN_REVOKED:"QR Ticket Revoked",
        REGISTRATION_NOT_FOUND:"Participant Not Registered",
        SESSION_MISMATCH:"Session Does Not Match This Ticket",
        ALREADY_CHECKED_IN:"Participant Already Checked In",
        SESSION_NOT_OPEN:"Check-In Window Closed",
        SESSION_CLOSED:"Session or Event Is Closed",
        UNAUTHORIZED_CHECKER:"Checker Authorization Required",
        FULL:"Session Capacity Reached"
      };
      if (result) {
        result.className = "scan-result " + (response.ok ? "success" : "error");
        result.textContent = messages[data.status] || data.message || "Unable to verify QR ticket.";
      }
      if (response.ok) idempotencyKey = window.crypto?.randomUUID?.() || `qr-${Date.now()}-${Math.random()}`;
    } catch (_) {
      if (result) { result.className = "scan-result error"; result.textContent = "Disconnected. Retry safely."; }
    } finally {
      submitCheckin.inFlight = false;
    }
  }

  if (manualForm) {
    const eventSelect = manualForm.querySelector("#event_id");
    const sessionSelect = manualForm.querySelector("#session_id");
    eventSelect?.addEventListener("change", () => {
      const eventId = eventSelect.value;
      let firstVisible = null;
      sessionSelect.querySelectorAll("option[data-event-id]").forEach(option => {
        const visible = option.dataset.eventId === eventId;
        option.hidden = !visible;
        option.disabled = !visible;
        if (visible && !firstVisible) firstVisible = option;
      });
      sessionSelect.disabled = !eventId || !firstVisible;
      sessionSelect.value = firstVisible ? firstVisible.value : "";
      idempotencyKey = window.crypto?.randomUUID?.() || `qr-${Date.now()}-${Math.random()}`;
    });
    manualForm.addEventListener("submit", event => {
      event.preventDefault();
      submitCheckin(manualForm.querySelector("#manual-token").value);
    });
    manualForm.querySelector("#manual-token")?.addEventListener("input", () => {
      idempotencyKey = window.crypto?.randomUUID?.() || `qr-${Date.now()}-${Math.random()}`;
    });
  }

  if (window.Html5Qrcode && document.querySelector("#qr-reader")) {
    const scanner = new Html5Qrcode("qr-reader");
    const cameraSelect = document.querySelector("#camera-select");
    const startCamera = document.querySelector("#start-camera");
    const stopCamera = document.querySelector("#stop-camera");
    const scannerFrame = document.querySelector("#scanner-frame");
    let activeCameraId = null;

    Html5Qrcode.getCameras().then(cameras => {
      if (!cameraSelect) return;
      cameraSelect.innerHTML = "";
      cameras.forEach((camera,index) => {
        const option = document.createElement("option");
        option.value = camera.id;
        option.textContent = camera.label || `Camera ${index + 1}`;
        cameraSelect.appendChild(option);
      });
      if (result) { result.className="scan-result"; result.textContent=cameras.length ? "Camera ready. Start the scanner." : "No camera found. Use manual QR token entry."; }
    }).catch(() => {
      if (result) { result.className="scan-result error"; result.textContent="Camera unavailable. Use manual QR token entry."; }
    });

    async function startScanner() {
      if (activeCameraId) return;
      const cameraId = cameraSelect?.value || {facingMode:"environment"};
      try {
        await scanner.start(cameraId,{fps:12,qrbox:{width:230,height:230},aspectRatio:1}, text => submitCheckin(text));
        activeCameraId = typeof cameraId === "string" ? cameraId : "environment";
        if (scannerFrame) scannerFrame.hidden = true;
        if (startCamera) startCamera.disabled = true;
        if (stopCamera) stopCamera.disabled = false;
      } catch (_) {
        if (result) { result.className="scan-result error"; result.textContent="Camera permission denied or unavailable. Use manual QR token entry."; }
      }
    }
    async function stopScanner() {
      if (!activeCameraId) return;
      try { await scanner.stop(); } catch (_) {}
      activeCameraId = null;
      if (scannerFrame) scannerFrame.hidden = false;
      if (startCamera) startCamera.disabled = false;
      if (stopCamera) stopCamera.disabled = true;
    }
    startCamera?.addEventListener("click", startScanner);
    stopCamera?.addEventListener("click", stopScanner);
    cameraSelect?.addEventListener("change", async () => {
      if (!activeCameraId) return;
      await stopScanner();
      await startScanner();
    });
    window.addEventListener("pagehide", () => {
      if (activeCameraId) scanner.stop().catch(() => {});
    });
  }

  setInterval(async () => {
    const live = document.querySelector(".last-updated");
    try {
      const response = await fetch("/api/dashboard/live");
      if (response.ok) {
        const payload = await response.json();
        if (live) live.textContent="Updated " + new Date().toLocaleTimeString();
        document.querySelectorAll(".connection").forEach(el => {
          el.classList.add("live");
          el.querySelector("em").textContent="Live";
        });
        payload.sessions.forEach(session => {
          document.querySelectorAll("[data-live-session]").forEach(el => {
            if (Number(el.dataset.liveSession) === session.id) el.textContent = `${session.accepted}/${session.capacity}`;
          });
        });
      }
    } catch (_) {
      document.querySelectorAll(".connection").forEach(el => {
        el.classList.remove("live");
        if (el.querySelector("em")) el.querySelector("em").textContent="Stale / Disconnected";
      });
      if (live) live.textContent="Stale - disconnected";
    }
  },10000);
});
