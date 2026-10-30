// API client for AI Lecture Note-Taker backend
const API = {
  baseUrl: window.location.origin,

  async getCourses() {
    const res = await fetch(`${this.baseUrl}/api/courses`);
    if (!res.ok) throw new Error(`Failed to fetch courses: ${res.statusText}`);
    return res.json();
  },

  async startLecture(courseId, title) {
    const res = await fetch(`${this.baseUrl}/api/lectures`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ course_id: courseId, title }),
    });
    if (!res.ok) throw new Error(`Failed to start lecture: ${await res.text()}`);
    return res.json();
  },

  async finishLecture(lectureId) {
    const res = await fetch(`${this.baseUrl}/api/lectures/${lectureId}/finish`, {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to finish lecture: ${await res.text()}`);
    return res.json();
  },

  async getLecture(lectureId) {
    const res = await fetch(`${this.baseUrl}/api/lectures/${lectureId}`);
    if (!res.ok) throw new Error(`Failed to fetch lecture: ${res.statusText}`);
    return res.json();
  },

  async getStudyPack(lectureId) {
    const res = await fetch(`${this.baseUrl}/api/lectures/${lectureId}/study-pack`);
    if (!res.ok) throw new Error(`Failed to fetch study pack: ${res.statusText}`);
    return res.json();
  },

  async getRecentLectures() {
    const res = await fetch(`${this.baseUrl}/api/lectures`);
    if (!res.ok) throw new Error(`Failed to list lectures: ${res.statusText}`);
    return res.json();
  },

  async uploadChunk(lectureId, chunkIndex, audioBlob) {
    const formData = new FormData();
    formData.append("chunk_index", chunkIndex);
    
    // Choose file extension based on MIME type
    const ext = audioBlob.type.includes("mp4") ? "mp4" : "webm";
    formData.append("audio", audioBlob, `chunk_${chunkIndex}.${ext}`);

    const res = await fetch(`${this.baseUrl}/api/lectures/${lectureId}/chunks`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) throw new Error(`Chunk upload failed (${res.status}): ${await res.text()}`);
    return res.json();
  },

  async checkHealth() {
    try {
      const res = await fetch(`${this.baseUrl}/api/health`, { cache: "no-store" });
      return res.ok;
    } catch {
      return false;
    }
  },
};
