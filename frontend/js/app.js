// Main Application Logic
document.addEventListener("DOMContentLoaded", () => {
  // Elements
  const viewSetup = document.getElementById("viewSetup");
  const viewRecording = document.getElementById("viewRecording");
  const viewDetail = document.getElementById("viewDetail");

  const courseSelect = document.getElementById("courseSelect");
  const lectureTitleInput = document.getElementById("lectureTitle");
  const startLectureForm = document.getElementById("startLectureForm");
  const recentLecturesList = document.getElementById("recentLecturesList");
  const refreshHistoryBtn = document.getElementById("refreshHistoryBtn");

  const activeCourseBadge = document.getElementById("activeCourseBadge");
  const activeLectureTitle = document.getElementById("activeLectureTitle");
  const recordingTimer = document.getElementById("recordingTimer");
  const finishLectureBtn = document.getElementById("finishLectureBtn");
  const bufferStatusContainer = document.getElementById("bufferStatusContainer");
  const bufferStatusText = document.getElementById("bufferStatusText");

  const transcriptFeed = document.getElementById("transcriptFeed");
  const waitingPlaceholder = document.getElementById("waitingPlaceholder");
  const segmentCountBadge = document.getElementById("segmentCount");
  const autoScrollCheck = document.getElementById("autoScrollCheck");
  const transcriptSearchInput = document.getElementById("transcriptSearchInput");

  const backToHomeBtn = document.getElementById("backToHomeBtn");
  const detailCourseCode = document.getElementById("detailCourseCode");
  const detailLectureTitle = document.getElementById("detailLectureTitle");
  const detailDate = document.getElementById("detailDate");
  const detailSegmentsList = document.getElementById("detailSegmentsList");

  const networkBadge = document.getElementById("networkBadge");
  const wakeLockBadge = document.getElementById("wakeLockBadge");

  // State
  let currentLecture = null;
  let timerInterval = null;
  let startTime = null;
  let segmentCount = 0;
  const recorder = new AudioRecorder(12000);
  const sseClient = new SSEClient();

  // 1. Navigation
  function showView(viewId) {
    [viewSetup, viewRecording, viewDetail].forEach((v) => v.classList.remove("active"));
    document.getElementById(viewId).classList.add("active");
  }

  // 2. Network & WakeLock status
  function updateNetworkStatus() {
    if (navigator.onLine) {
      networkBadge.className = "badge badge-online";
      networkBadge.textContent = "🟢 Online";
      // Try draining buffer if we came back online
      if (currentLecture) {
        Storage.drainQueue(currentLecture.id, updateBufferUI);
      }
    } else {
      networkBadge.className = "badge badge-offline";
      networkBadge.textContent = "🟡 Offline";
    }
  }

  window.addEventListener("online", updateNetworkStatus);
  window.addEventListener("offline", updateNetworkStatus);
  updateNetworkStatus();

  function updateBufferUI(count) {
    if (count > 0) {
      bufferStatusContainer.classList.remove("hidden");
      bufferStatusText.textContent = `${count} audio chunk(s) buffered offline`;
    } else {
      bufferStatusContainer.classList.add("hidden");
    }
  }

  // 3. Load Courses
  async function loadCourses() {
    try {
      const courses = await API.getCourses();
      courseSelect.innerHTML = "";
      if (courses.length === 0) {
        courseSelect.innerHTML = '<option value="" disabled>No courses available</option>';
        return;
      }
      courses.forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c.id;
        opt.textContent = `${c.name} (${c.id})`;
        courseSelect.appendChild(opt);
      });
    } catch (err) {
      console.error("Failed to load courses:", err);
      courseSelect.innerHTML = '<option value="" disabled>Failed to load courses</option>';
    }
  }

  // 4. Load Recent Lectures
  async function loadRecentLectures() {
    try {
      const lectures = await API.getRecentLectures();
      if (!lectures || lectures.length === 0) {
        recentLecturesList.innerHTML = '<p class="empty-state">No lectures recorded yet.</p>';
        return;
      }

      recentLecturesList.innerHTML = "";
      lectures.slice(0, 10).forEach((lec) => {
        const row = document.createElement("div");
        row.className = "lecture-row";
        const dateStr = new Date(lec.started_at).toLocaleDateString([], {
          month: "short",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
        });

        row.innerHTML = `
          <div class="lecture-row-info">
            <h4>${escapeHtml(lec.title)}</h4>
            <span>${escapeHtml(lec.course_id)} • ${dateStr} • ${lec.status}</span>
          </div>
          <span class="badge ${lec.status === 'completed' ? 'badge-dim' : 'badge-online'}">${lec.status}</span>
        `;

        row.addEventListener("click", () => openLectureDetail(lec.id));
        recentLecturesList.appendChild(row);
      });
    } catch (err) {
      console.error("Failed to load lectures:", err);
      recentLecturesList.innerHTML = '<p class="empty-state">Error loading history.</p>';
    }
  }

  refreshHistoryBtn.addEventListener("click", loadRecentLectures);

  // 5. Start Recording Lecture
  startLectureForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const courseId = courseSelect.value;
    const title = lectureTitleInput.value.trim();
    if (!courseId || !title) return;

    try {
      const startBtn = document.getElementById("startBtn");
      startBtn.disabled = true;
      startBtn.textContent = "Starting session...";

      currentLecture = await API.startLecture(courseId, title);

      // Setup live view
      activeCourseBadge.textContent = currentLecture.course_id;
      activeLectureTitle.textContent = currentLecture.title;
      transcriptFeed.innerHTML = "";
      transcriptFeed.appendChild(waitingPlaceholder);
      waitingPlaceholder.classList.remove("hidden");
      segmentCount = 0;
      segmentCountBadge.textContent = "0 segments";

      showView("viewRecording");
      startTimer();

      // Start Audio Recording
      await recorder.start(async (blob, chunkIndex) => {
        console.log(`[Recorder] Chunk ${chunkIndex} ready (${Math.round(blob.size / 1024)} KB). Storing...`);
        // Save to IndexedDB
        await Storage.enqueueChunk(currentLecture.id, chunkIndex, blob);
        // Drain queue
        Storage.drainQueue(currentLecture.id, updateBufferUI);
      });

      wakeLockBadge.className = "badge badge-online";

      // Connect SSE
      sseClient.connect(currentLecture.id, handleNewSegment, (err) => {
        console.warn("[App] SSE error:", err);
      });
    } catch (err) {
      alert(`Failed to start lecture: ${err.message}`);
    } finally {
      const startBtn = document.getElementById("startBtn");
      startBtn.disabled = false;
      startBtn.innerHTML = '<span class="btn-icon">●</span> Start Recording';
    }
  });

  // 6. Handle Incoming Live Segment
  function handleNewSegment(segment) {
    if (waitingPlaceholder.parentNode) {
      waitingPlaceholder.remove();
    }

    segmentCount++;
    segmentCountBadge.textContent = `${segmentCount} segment${segmentCount === 1 ? '' : 's'}`;

    const item = document.createElement("div");
    item.className = "transcript-item";
    item.dataset.text = (segment.original_text || "").toLowerCase();

    const startMin = formatTimeSec(segment.start_time);
    const endMin = formatTimeSec(segment.end_time);

    let html = `
      <div class="item-meta">
        <span class="item-timestamp">${startMin} – ${endMin}</span>
      </div>
      <div class="item-text">${escapeHtml(segment.original_text)}</div>
    `;

    if (segment.english_text) {
      html += `<div class="item-translation">${escapeHtml(segment.english_text)}</div>`;
    }

    item.innerHTML = html;
    transcriptFeed.appendChild(item);

    if (autoScrollCheck.checked) {
      transcriptFeed.scrollTop = transcriptFeed.scrollHeight;
    }
  }

  // 7. Finish Lecture
  finishLectureBtn.addEventListener("click", async () => {
    if (!confirm("Are you sure you want to finish this lecture recording?")) return;

    finishLectureBtn.disabled = true;
    finishLectureBtn.textContent = "Finalizing...";

    // 1. Stop recorder
    recorder.stop();
    stopTimer();
    wakeLockBadge.className = "badge badge-dim";

    // 2. Disconnect SSE
    sseClient.disconnect();

    // 3. Ensure any pending chunks in IndexedDB finish uploading
    await Storage.drainQueue(currentLecture.id, updateBufferUI);

    // 4. Mark lecture finished on server
    try {
      await API.finishLecture(currentLecture.id);
      await loadRecentLectures();
      openLectureDetail(currentLecture.id);
    } catch (err) {
      alert(`Error finishing lecture: ${err.message}`);
      showView("viewSetup");
    } finally {
      finishLectureBtn.disabled = false;
      finishLectureBtn.textContent = "■ Finish Lecture";
      currentLecture = null;
    }
  });

  // 8. Lecture Detail View
  async function openLectureDetail(lectureId) {
    try {
      const lecture = await API.getLecture(lectureId);
      detailCourseCode.textContent = lecture.course_id;
      detailLectureTitle.textContent = lecture.title;
      detailDate.textContent = new Date(lecture.started_at).toLocaleString();

      detailSegmentsList.innerHTML = "";
      if (!lecture.segments || lecture.segments.length === 0) {
        detailSegmentsList.innerHTML = '<p class="empty-state">No transcript segments recorded for this lecture.</p>';
      } else {
        lecture.segments.forEach((seg) => {
          const item = document.createElement("div");
          item.className = "transcript-item";
          const startMin = formatTimeSec(seg.start_time);
          const endMin = formatTimeSec(seg.end_time);

          let html = `
            <div class="item-meta">
              <span class="item-timestamp">${startMin} – ${endMin}</span>
            </div>
            <div class="item-text">${escapeHtml(seg.original_text)}</div>
          `;
          if (seg.english_text) {
            html += `<div class="item-translation">${escapeHtml(seg.english_text)}</div>`;
          }
          item.innerHTML = html;
          detailSegmentsList.appendChild(item);
        });
      }

      showView("viewDetail");
    } catch (err) {
      alert(`Failed to load lecture details: ${err.message}`);
    }
  }

  backToHomeBtn.addEventListener("click", () => {
    showView("viewSetup");
    loadRecentLectures();
  });

  // 9. Search within live transcript
  transcriptSearchInput.addEventListener("input", (e) => {
    const q = e.target.value.toLowerCase().trim();
    const items = transcriptFeed.querySelectorAll(".transcript-item");
    items.forEach((item) => {
      if (!q || item.dataset.text.includes(q)) {
        item.style.display = "";
      } else {
        item.style.display = "none";
      }
    });
  });

  // 10. Timer helper
  function startTimer() {
    startTime = Date.now();
    recordingTimer.textContent = "00:00:00";
    timerInterval = setInterval(() => {
      const elapsed = Math.floor((Date.now() - startTime) / 1000);
      const hrs = String(Math.floor(elapsed / 3600)).padStart(2, "0");
      const mins = String(Math.floor((elapsed % 3600) / 60)).padStart(2, "0");
      const secs = String(elapsed % 60).padStart(2, "0");
      recordingTimer.textContent = `${hrs}:${mins}:${secs}`;
    }, 1000);
  }

  function stopTimer() {
    if (timerInterval) clearInterval(timerInterval);
    timerInterval = null;
  }

  function formatTimeSec(seconds) {
    const totalSec = Math.floor(seconds || 0);
    const m = Math.floor(totalSec / 60);
    const s = totalSec % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }

  function escapeHtml(str) {
    if (!str) return "";
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  // Initial Boot
  loadCourses();
  loadRecentLectures();
});
