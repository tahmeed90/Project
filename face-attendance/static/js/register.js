(() => {
  const video = document.getElementById("video");
  const canvas = document.getElementById("canvas");
  const cameraMsg = document.getElementById("cameraMsg");
  const cameraFrame = document.getElementById("cameraFrame");
  const captureBtn = document.getElementById("captureBtn");
  const retakeBtn = document.getElementById("retakeBtn");
  const saveBtn = document.getElementById("saveBtn");
  const form = document.getElementById("registerForm");
  const nameInput = document.getElementById("nameInput");
  const rollInput = document.getElementById("rollInput");
  const formMessage = document.getElementById("formMessage");
  const studentList = document.getElementById("studentList");
  const studentCount = document.getElementById("studentCount");

  let capturedImage = null;
  let stream = null;

  async function startCamera() {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 }, audio: false });
      video.srcObject = stream;
      cameraMsg.hidden = true;
    } catch (err) {
      cameraMsg.textContent = "Camera access denied. Allow camera permissions and reload.";
      cameraMsg.hidden = false;
    }
  }

  function showMessage(text, type) {
    formMessage.textContent = text;
    formMessage.className = "form-message " + type;
    formMessage.hidden = false;
  }

  function escapeHtml(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  async function loadStudents() {
    try {
      const res = await fetch("/api/students");
      const data = await res.json();
      if (!data.ok) throw new Error(data.message || "Unable to load students.");
      renderStudents(data.students || []);
    } catch (err) {
      studentList.innerHTML = '<div class="empty-state"><p>Unable to load registered students.</p></div>';
    }
  }

  function renderStudents(students) {
    studentCount.textContent = students.length;

    if (!students.length) {
      studentList.innerHTML = '<div class="empty-state"><p>No students registered yet.</p><p class="empty-sub">Capture a face to add the first student.</p></div>';
      return;
    }

    studentList.innerHTML = students.map((student) => {
      const registeredAt = student.registered_at ? new Date(student.registered_at).toLocaleString() : "Unknown";
      const rollNo = student.roll_no ? `<span class="student-roll">${escapeHtml(student.roll_no)}</span>` : "";
      return `
        <div class="student-item">
          <div class="student-main">
            <div class="student-name-row">
              <strong>${escapeHtml(student.name)}</strong>
              ${rollNo}
            </div>
            <div class="student-meta">Registered ${escapeHtml(registeredAt)}</div>
          </div>
          <button class="btn btn-ghost btn-sm remove-student-btn" data-student-id="${student.id}" type="button">Remove</button>
        </div>
      `;
    }).join("");

    studentList.querySelectorAll(".remove-student-btn").forEach((button) => {
      button.addEventListener("click", async () => {
        const studentId = button.dataset.studentId;
        button.disabled = true;
        button.textContent = "Removing…";

        try {
          const res = await fetch(`/api/students/${studentId}`, { method: "DELETE" });
          const data = await res.json();
          if (!data.ok) throw new Error(data.message || "Could not remove student.");
          showMessage(data.message, "success");
          await loadStudents();
        } catch (err) {
          showMessage(err.message || "Could not remove student.", "error");
          button.disabled = false;
          button.textContent = "Remove";
        }
      });
    });
  }

  captureBtn.addEventListener("click", () => {
    const ctx = canvas.getContext("2d");
    canvas.width = video.videoWidth || 640;
    canvas.height = video.videoHeight || 480;
    // Mirror the capture to match the mirrored preview
    ctx.translate(canvas.width, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    capturedImage = canvas.toDataURL("image/jpeg", 0.92);

    video.hidden = true;
    canvas.hidden = false;
    cameraFrame.classList.add("frozen");
    captureBtn.hidden = true;
    retakeBtn.hidden = false;
    saveBtn.disabled = false;
  });

  retakeBtn.addEventListener("click", () => {
    capturedImage = null;
    video.hidden = false;
    canvas.hidden = true;
    cameraFrame.classList.remove("frozen");
    captureBtn.hidden = false;
    retakeBtn.hidden = true;
    saveBtn.disabled = true;
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!capturedImage) {
      showMessage("Capture a face photo first.", "error");
      return;
    }
    const name = nameInput.value.trim();
    if (!name) {
      showMessage("Please enter a name.", "error");
      return;
    }

    saveBtn.disabled = true;
    saveBtn.textContent = "Saving…";

    try {
      const res = await fetch("/api/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name,
          roll_no: rollInput.value.trim(),
          image: capturedImage,
        }),
      });
      const data = await res.json();
      if (data.ok) {
        showMessage(data.message, "success");
        form.reset();
        retakeBtn.click();
        await loadStudents();
      } else {
        showMessage(data.message || "Registration failed.", "error");
        saveBtn.disabled = false;
      }
    } catch (err) {
      showMessage("Could not reach the server.", "error");
      saveBtn.disabled = false;
    } finally {
      saveBtn.textContent = "Save student";
    }
  });

  startCamera();
  loadStudents();
})();
