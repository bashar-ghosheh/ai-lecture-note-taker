// Audio Capture Engine with 12s independent chunking & Screen WakeLock
class AudioRecorder {
  constructor(chunkDurationMs = 12000) {
    self = this;
    this.chunkDurationMs = chunkDurationMs;
    this.stream = null;
    this.currentRecorder = null;
    this.chunkIndex = 0;
    this.isRecording = false;
    this.wakeLock = null;
    this.chunkTimer = null;
    this.onChunkReady = null;
    this.mimeType = this._detectSupportedMimeType();

    // Re-acquire wake lock if tab is switched back
    document.addEventListener("visibilitychange", () => {
      if (this.isRecording && document.visibilityState === "visible") {
        this._requestWakeLock();
      }
    });
  }

  _detectSupportedMimeType() {
    const candidates = [
      "audio/webm;codecs=opus",
      "audio/webm",
      "audio/mp4",
      "audio/aac",
      "audio/ogg;codecs=opus",
    ];
    for (const type of candidates) {
      if (typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(type)) {
        return type;
      }
    }
    return ""; // Browser will use its default
  }

  async _requestWakeLock() {
    if ("wakeLock" in navigator) {
      try {
        this.wakeLock = await navigator.wakeLock.request("screen");
        this.wakeLock.addEventListener("release", () => {
          this.wakeLock = null;
        });
        return true;
      } catch (err) {
        console.warn("[WakeLock] Could not acquire lock:", err);
      }
    }
    return false;
  }

  _releaseWakeLock() {
    if (this.wakeLock) {
      this.wakeLock.release().catch(() => {});
      this.wakeLock = null;
    }
  }

  async start(onChunkReady) {
    if (this.isRecording) return;
    this.onChunkReady = onChunkReady;
    this.chunkIndex = 0;

    // Request high-quality speech microphone access
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      },
    });

    this.isRecording = true;
    await this._requestWakeLock();
    this._startNextChunk();
  }

  _startNextChunk() {
    if (!this.isRecording || !this.stream) return;

    const recordedChunks = [];
    const options = this.mimeType ? { mimeType: this.mimeType } : {};
    
    try {
      this.currentRecorder = new MediaRecorder(this.stream, options);
    } catch (e) {
      console.warn("[MediaRecorder] Fallback to default options:", e);
      this.currentRecorder = new MediaRecorder(this.stream);
    }

    const currentIdx = this.chunkIndex++;

    this.currentRecorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) {
        recordedChunks.push(event.data);
      }
    };

    this.currentRecorder.onstop = () => {
      if (recordedChunks.length > 0) {
        const audioBlob = new Blob(recordedChunks, {
          type: this.currentRecorder.mimeType || this.mimeType || "audio/webm",
        });
        if (this.onChunkReady) {
          this.onChunkReady(audioBlob, currentIdx);
        }
      }

      // Immediately start the next chunk cycle if still recording
      if (this.isRecording) {
        this._startNextChunk();
      }
    };

    this.currentRecorder.start();

    // Cycle recorder after chunkDurationMs to create independent valid containers
    this.chunkTimer = setTimeout(() => {
      if (this.currentRecorder && this.currentRecorder.state === "recording") {
        this.currentRecorder.stop();
      }
    }, this.chunkDurationMs);
  }

  stop() {
    this.isRecording = false;
    clearTimeout(this.chunkTimer);

    if (this.currentRecorder && this.currentRecorder.state === "recording") {
      this.currentRecorder.stop();
    }

    if (this.stream) {
      this.stream.getTracks().forEach((track) => track.stop());
      this.stream = null;
    }

    this._releaseWakeLock();
  }
}
