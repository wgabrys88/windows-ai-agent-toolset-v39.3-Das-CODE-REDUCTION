```python
"""
FRANZ — FULL ARCHITECTURE ANALYSIS (based on all attached files + latest logs)

Current Status Summary:
The system is running in one terminal (good), screenshots are saved, mouse moves on turn 1, but the core "visual memory" proxy flow is broken.

Detailed Problems:

1. **Canvas Annotation Flow is Unreliable (Critical)**
   - In franz.py line ~175: `_render_event.wait(timeout=8)` times out almost every turn ("Canvas annotation timeout")
   - canvas.html polls /render_job and should POST to /annotated after drawing heat + markers
   - But the POST never arrives reliably → _render_job stays set, annotated_b64 is never updated
   - This means VLM always receives raw screenshot (or empty), never the annotated one with orange heat zones

2. **VLM is Called but Often Returns Empty**
   - Logs show "VLM returned 0 chars" or very short/partial responses
   - The model (Qwen3-VL) is receiving the image, but the strict system prompt is not being followed consistently
   - Sometimes it outputs PART 1 + PART 2, sometimes nothing → story stays in fallback loop

3. **Dashboard Buttons Do Not Work**
   - Panel.html has buttons for Debug, Region Select, Tools, Pause/Resume, Clear
   - Endpoints like /debug/execute, /pause, /unpause, /crop, /allowed_tools, /region are not implemented in franz.py
   - Clicking them does nothing or causes errors

4. **HTTP Connection Instability**
   - Repeated "ConnectionAbortedError: [WinError 10053]" on /render_job and /annotated
   - Browser keeps reconnecting ("Disconnected" → "Connected" loop in header)
   - This is because the single-threaded HTTP server in franz.py cannot handle concurrent polling from canvas.html + SSE + xhr calls

5. **No Proper Turn Broadcasting to Panel**
   - Panel.html expects full turn objects with "request", "response", "latency_ms", "actions", etc.
   - Current broadcast only sends minimal data → VLM Input / VLM Output / Turn Info panels stay empty or outdated

6. **No Health Endpoint**
   - Panel.html polls /health for paused status, screen size, etc. — not implemented

7. **Render Job Race Condition**
   - _render_job is set, but canvas.html may poll before it's ready or after it's cleared
   - Leads to "waiting" status in canvas and missing heatmap on the image sent to VLM

8. **Old Run Folder Reuse**
   - Sometimes starts in previous run folder instead of creating new one → state.json and turns.jsonl get mixed

9. **Missing Proxy Logic**
   - Original design (panel.py) waited synchronously for canvas to finish annotation before sending to VLM
   - Current franz.py uses async event + timeout → breaks the "VLM sees annotated image" guarantee you wanted

10. **No Error Recovery**
    - When canvas fails, no fallback to raw screenshot is wanted (per your request), so VLM gets nothing or raw

Overall:
The modular JSON pipeline is correct.
The single starter (franz.py) is correct.
The heatmap canvas code is correct.
The only missing piece is a robust, blocking proxy layer that guarantees the annotated image reaches the VLM every turn, and full implementation of all panel buttons.

The current design is 90% there — just the annotation synchronization between browser and server is fragile on Windows.

"""
```