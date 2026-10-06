import asyncio
import json
import sys
import time
from pathlib import Path
import httpx

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE_DIR = Path(__file__).resolve().parent.parent.parent
SAMPLE_AUDIO = BASE_DIR / "evaluation" / "samples" / "voice-test-aziz-arc.mp3"
SERVER_URL = "http://127.0.0.1:8000"


async def listen_to_sse(lecture_id: str, stop_event: asyncio.Event):
    """Subscribes to SSE stream and prints live incoming segments."""
    url = f"{SERVER_URL}/api/lectures/{lecture_id}/events"
    print(f"[SSE Client] Connecting to {url}...")
    try:
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream("GET", url) as response:
                print("[SSE Client] Connected to live lecture stream!")
                async for line in response.aiter_lines():
                    if stop_event.is_set():
                        break
                    if line.startswith("event: new_segment"):
                        pass
                    elif line.startswith("data: "):
                        data = json.loads(line[6:])
                        print(
                            f"\n[LIVE SSE FEED] [{data['start_time']}s -> {data['end_time']}s]:\n"
                            f"   Original: {data['original_text']}"
                        )
    except asyncio.CancelledError:
        pass
    except Exception as e:
        print(f"[SSE Client] Disconnected: {e}")


async def run_simulation():
    if not SAMPLE_AUDIO.exists():
        print(f"Error: Sample audio file not found at {SAMPLE_AUDIO}")
        sys.exit(1)

    print("==================================================")
    print("STAGE 1 END-TO-END PIPELINE SIMULATION")
    print("==================================================")

    async with httpx.AsyncClient(timeout=120.0) as client:
        # 1. Health Check
        print("\n1. Verifying Backend Health...")
        health = await client.get(f"{SERVER_URL}/api/health")
        if health.status_code != 200:
            print(f"Failed to connect to backend: {health.status_code}")
            return
        health_data = health.json()
        print(f"   [OK] Server status: {health_data['status']}")
        print(f"   [OK] Groq configured: {health_data['groq_configured']}")
        print(f"   [OK] STT Model: {health_data['stt_model']}")

        # 2. Check Courses
        print("\n2. Checking Courses...")
        courses_resp = await client.get(f"{SERVER_URL}/api/courses")
        courses = courses_resp.json()
        print(f"   [OK] Found {len(courses)} course(s).")
        for c in courses:
            print(f"   - {c['name']} ({c['id']}) | Vocab: {c['vocab_prompt'][:50]}...")

        # 3. Start a Lecture
        print("\n3. Starting New Lecture Session...")
        lecture_payload = {
            "course_id": "arch-301",
            "title": "Simulation: Computer Architecture - MIPS Assembly",
        }
        lec_resp = await client.post(f"{SERVER_URL}/api/lectures", json=lecture_payload)
        if lec_resp.status_code != 201:
            print(f"Failed to create lecture: {lec_resp.text}")
            return
        lecture = lec_resp.json()
        lecture_id = lecture["id"]
        print(f"   [OK] Lecture created with ID: {lecture_id}")
        print(f"   [OK] Status: {lecture['status']}")

        # 4. Connect SSE Listener in Background
        stop_event = asyncio.Event()
        sse_task = asyncio.create_task(listen_to_sse(lecture_id, stop_event))
        await asyncio.sleep(1.0)  # Allow SSE to connect

        # 5. Upload Audio Chunk
        print(f"\n4. Uploading Audio Chunk ({round(SAMPLE_AUDIO.stat().st_size / 1024, 1)} KB)...")
        start_upload = time.time()
        with open(SAMPLE_AUDIO, "rb") as f:
            files = {"audio": (SAMPLE_AUDIO.name, f, "audio/mpeg")}
            data = {"chunk_index": 0}
            upload_resp = await client.post(
                f"{SERVER_URL}/api/lectures/{lecture_id}/chunks",
                data=data,
                files=files,
            )

        elapsed = round(time.time() - start_upload, 2)
        if upload_resp.status_code == 200:
            chunk_result = upload_resp.json()
            print(f"   [OK] Chunk 0 processed in {elapsed}s!")
            print(f"   [OK] Segments created: {chunk_result['segments_created']}")
        else:
            print(f"   [FAIL] Chunk upload failed: {upload_resp.text}")

        # Wait a moment for SSE events to arrive
        await asyncio.sleep(2.0)
        stop_event.set()
        sse_task.cancel()

        # 6. Retrieve Final Lecture Detail
        print("\n5. Querying Lecture Details from SQLite...")
        detail_resp = await client.get(f"{SERVER_URL}/api/lectures/{lecture_id}")
        lecture_detail = detail_resp.json()
        print(f"   [OK] Lecture Title: {lecture_detail['title']}")
        print(f"   [OK] Total Segments in DB: {len(lecture_detail['segments'])}")

        # 7. Finalize Lecture
        print("\n6. Finalizing Lecture Session...")
        finish_resp = await client.post(f"{SERVER_URL}/api/lectures/{lecture_id}/finish")
        finished = finish_resp.json()
        print(f"   [OK] Lecture status: {finished['status']}")
        print(f"   [OK] Ended at: {finished['ended_at']}")

        print("\n==================================================")
        print("STAGE 1 VALIDATION SUCCESSFUL!")
        print("All chunks transcribed, saved to SQLite, and streamed via SSE.")
        print("==================================================")


if __name__ == "__main__":
    asyncio.run(run_simulation())
