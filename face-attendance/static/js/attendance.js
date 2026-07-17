(() => {
  const video = document.getElementById("video");
  const canvas = document.getElementById("canvas");
  const cameraMsg = document.getElementById("cameraMsg");
  const reticle = document.getElementById("reticle");
  const scanNowBtn = document.getElementById("scanNowBtn");
  const autoScanToggle = document.getElementById("autoScanToggle");
  const resultToast = document.getElementById("resultToast");
  const resultName = document.getElementById("resultName");
  const resultStatus = document.getElementById("resultStatus");
  const attendanceBody = document.getElementById("attendanceBody");
  const logDate = document.getElementById("logDate");
  const cutoffInput = document.getElementById("cutoffInput");
  const saveCutoffBtn = document.getElementById("saveCutoffBtn");

  let stream = null;
  let scanTimer = null;
  let busy = false;

  async function startCamera() {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 }, audio: false });
      video.srcObject = stream;
      cameraMsg.hidden = true;
      reticle.classList.add("scanning");
      scheduleAutoScan();
    } catch (err) {
      cameraMsg.textContent = "Camera access denied. Allow camera permissions and reload.";
      cameraMsg.hidden = false;
    }
  }

  function captureFrame() {
    const ctx = canvas.getContext("2d");
    canvas.width = video.videoWidth || 640;
    canvas.height = video.videoHeight || 480;
    ctx.translate(canvas.width, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.85);
  }

  function setReticleState(state) {
    reticle.classList.remove("match-ok", "match-late", "match-unknown", "scanning");
    if (state === "ok") reticle.classList.add("match-ok");
    else if (state === "late") reticle.classList.add("match-late");
    else if (state === "unknown") reticle.classList.add("match-unknown");
    else reticle.classList.add("scanning");
  }

  function showResultToast(name, statusLabel, cssClass) {
    resultName.textContent = name;
    resultStatus.textContent = statusLabel;
    resultStatus.className = "result-status " + cssClass;
    resultToast.hidden = false;
    clearTimeout(showResultToast._t);
    showResultToast._t = setTimeout(() => {
      resultToast.hidden = true;
      setReticleState("scanning");
    }, 2600);
  }

  async function scanOnce() {
    if (busy || !stream) return;
    busy = true;
    try {
      const image = captureFrame();
      const res = await fetch("/api/recognize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ image }),
      });
      const data = await res.json();
      if (!data.ok) {
        busy = false;
        return;
      }
      if (data.results && data.results.length > 0) {
        for (const r of data.results) {
          if (r.name === "Unknown") {
            setReticleState("unknown");
            showResultToast("Unrecognized face", "No match", "unknown");
            continue;
          }
          const isLate = r.status === "Late";
          setReticleState(isLate ? "late" : "ok");
          const label = r.already_marked ? `Already marked · ${r.status}` : r.status;
          showResultToast(r.name, label, isLate ? "late" : "ok");
        }
        refreshTable();
      }
    } catch (err) {
      // Silent fail on a single scan tick; next tick will retry.
    } finally {
      busy = false;
    }
  }

  function scheduleAutoScan() {
    clearInterval(scanTimer);
    if (autoScanToggle.checked) {
      scanTimer = setInterval(scanOnce, 2500);
    }
  }

  autoScanToggle.addEventListener("change", scheduleAutoScan);
  scanNowBtn.addEventListener("click", scanOnce);

  async function refreshTable() {
    try {
      const res = await fetch("/api/attendance/today");
      const data = await res.json();
      if (!data.ok) return;
      logDate.textContent = data.date;
      if (data.records.length === 0) {
        attendanceBody.innerHTML = '<tr><td colspan="3" class="empty-cell">No check-ins yet.</td></tr>';
        return;
      }
      attendanceBody.innerHTML = data.records
        .map(
          (r) => `<tr>
            <td>${escapeHtml(r.name)}</td>
            <td class="mono">${escapeHtml(r.time_in)}</td>
            <td><span class="badge ${r.status === "Late" ? "badge-late" : "badge-ok"}">${escapeHtml(r.status)}</span></td>
          </tr>`
        )
        .join("");
    } catch (err) {
      /* ignore transient errors */
    }
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
  }

  saveCutoffBtn.addEventListener("click", async () => {
    saveCutoffBtn.disabled = true;
    saveCutoffBtn.textContent = "Saving…";
    try {
      await fetch("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cutoff_time: cutoffInput.value }),
      });
      saveCutoffBtn.textContent = "Saved";
      setTimeout(() => (saveCutoffBtn.textContent = "Save"), 1400);
    } catch (err) {
      saveCutoffBtn.textContent = "Save";
    } finally {
      saveCutoffBtn.disabled = false;
    }
  });

  refreshTable();
  setInterval(refreshTable, 6000);
  startCamera();
})();
