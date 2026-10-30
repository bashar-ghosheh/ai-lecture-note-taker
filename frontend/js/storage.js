// IndexedDB Queue for Offline Chunk Buffering & Sync
const Storage = {
  db: null,
  dbName: "LectureNotesDB",
  storeName: "chunk_queue",
  isDraining: false,

  async initDB() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(this.dbName, 1);
      request.onupgradeneeded = (event) => {
        const db = event.target.result;
        if (!db.objectStoreNames.contains(this.storeName)) {
          const store = db.createObjectStore(this.storeName, { keyPath: "id" });
          store.createIndex("lectureId", "lectureId", { unique: false });
          store.createIndex("status", "status", { unique: false });
        }
      };
      request.onsuccess = (event) => {
        this.db = event.target.result;
        resolve(this.db);
      };
      request.onerror = (event) => {
        console.error("IndexedDB open error:", event.target.error);
        reject(event.target.error);
      };
    });
  },

  async enqueueChunk(lectureId, chunkIndex, audioBlob) {
    if (!this.db) await this.initDB();
    const item = {
      id: `${lectureId}_${chunkIndex}`,
      lectureId,
      chunkIndex,
      blob: audioBlob,
      mimeType: audioBlob.type,
      size: audioBlob.size,
      status: "pending",
      timestamp: Date.now(),
    };

    return new Promise((resolve, reject) => {
      const tx = this.db.transaction(this.storeName, "readwrite");
      const store = tx.objectStore(this.storeName);
      const req = store.put(item);
      req.onsuccess = () => resolve(item);
      req.onerror = () => reject(req.error);
    });
  },

  async getPendingChunks(lectureId) {
    if (!this.db) await this.initDB();
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction(this.storeName, "readonly");
      const store = tx.objectStore(this.storeName);
      const req = store.getAll();
      req.onsuccess = () => {
        const all = req.result || [];
        const filtered = all
          .filter((c) => c.lectureId === lectureId && c.status === "pending")
          .sort((a, b) => a.chunkIndex - b.chunkIndex);
        resolve(filtered);
      };
      req.onerror = () => reject(req.error);
    });
  },

  async deleteChunk(chunkId) {
    if (!this.db) await this.initDB();
    return new Promise((resolve, reject) => {
      const tx = this.db.transaction(this.storeName, "readwrite");
      const store = tx.objectStore(this.storeName);
      const req = store.delete(chunkId);
      req.onsuccess = () => resolve();
      req.onerror = () => reject(req.error);
    });
  },

  async getPendingCount(lectureId) {
    const list = await this.getPendingChunks(lectureId);
    return list.length;
  },

  async drainQueue(lectureId, onStatusChange) {
    if (this.isDraining) return this.getPendingCount(lectureId);
    this.isDraining = true;

    try {
      while (true) {
        const pending = await this.getPendingChunks(lectureId);
        if (onStatusChange) {
          onStatusChange(pending.length);
        }

        if (pending.length === 0) {
          break;
        }

        const chunk = pending[0];
        try {
          // Attempt upload to backend
          await API.uploadChunk(chunk.lectureId, chunk.chunkIndex, chunk.blob);
          // Delete from IndexedDB upon success
          await this.deleteChunk(chunk.id);
        } catch (err) {
          console.warn(`[Sync] Failed to upload chunk ${chunk.chunkIndex}, will retry:`, err);
          // Stop draining loop on error (wait for next trigger / connection restore)
          break;
        }
      }
    } finally {
      this.isDraining = false;
      const remaining = await this.getPendingCount(lectureId);
      if (onStatusChange) {
        onStatusChange(remaining);
      }
      return remaining;
    }
  },
};
