// SSE Client for real-time live transcript updates
class SSEClient {
  constructor() {
    this.eventSource = null;
  }

  connect(lectureId, onSegment, onError) {
    this.disconnect();

    const url = `/api/lectures/${lectureId}/events`;
    this.eventSource = new EventSource(url);

    this.eventSource.addEventListener("new_segment", (event) => {
      try {
        const data = JSON.parse(event.data);
        if (onSegment) onSegment(data);
      } catch (err) {
        console.error("[SSE] Failed to parse segment data:", err);
      }
    });

    this.eventSource.onerror = (err) => {
      console.warn("[SSE] Connection interrupted, EventSource will retry:", err);
      if (onError) onError(err);
    };

    console.log(`[SSE] Connected to ${url}`);
  }

  disconnect() {
    if (this.eventSource) {
      this.eventSource.close();
      this.eventSource = null;
      console.log("[SSE] Disconnected.");
    }
  }
}
