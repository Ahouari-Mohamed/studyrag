import json
import os

import httpx


GATEWAY_URL = os.getenv(
    "GATEWAY_URL",
    "http://localhost:8000",
)

TEST_PROVIDER = os.getenv(
    "TEST_LLM_PROVIDER",
    "gemini",
)


def test_complete_rag_pipeline():

    payload = {
        "question": "Explain the TCP three-way handshake",
        "course": None,
        "top_k": 3,
        "provider": TEST_PROVIDER,
    }

    events = []

    print("\nSending question to StudyRAG gateway...\n")

    with httpx.Client(timeout=180.0) as client:

        with client.stream(
            "POST",
            f"{GATEWAY_URL}/chat",
            json=payload,
        ) as response:

            assert response.status_code == 200, (
                f"HTTP {response.status_code}: "
                f"{response.read().decode('utf-8', errors='replace')}"
            )

            assert "text/event-stream" in response.headers.get(
                "content-type", ""
            )

            for line in response.iter_lines():

                if not line.startswith("data:"):
                    continue

                raw_data = line[len("data:"):].strip()

                if not raw_data:
                    continue

                event = json.loads(raw_data)
                events.append(event)

                if event["type"] == "token":

                    print(
                        event.get("text", ""),
                        end="",
                        flush=True,
                    )

                elif event["type"] == "sources":

                    print("\n\nRetrieved sources:")

                    for source in event.get("sources", []):

                        print(
                            f"- {source.get('file')} "
                            f"(page {source.get('page')})"
                        )

                elif event["type"] == "done":

                    print("\n\nGeneration completed.")

                    print(
                        "Provider:",
                        event.get("provider_used"),
                    )

                    print(
                        "Model:",
                        event.get("model"),
                    )

                    print(
                        "Fallback:",
                        event.get("fallback"),
                    )

                    print(
                        "Total time:",
                        event.get("total_ms"),
                        "ms",
                    )

                elif event["type"] == "error":

                    raise AssertionError(
                        f"Gateway returned an error: {event}"
                    )

    # ------------------------------------------
    # Validate events
    # ------------------------------------------

    event_types = [
        event["type"]
        for event in events
    ]

    token_events = [
        event for event in events
        if event["type"] == "token"
    ]

    source_events = [
        event for event in events
        if event["type"] == "sources"
    ]

    done_events = [
        event for event in events
        if event["type"] == "done"
    ]

    # Must receive generated text
    assert token_events, "No answer tokens received."

    answer = "".join(
        event.get("text", "")
        for event in token_events
    )

    assert answer.strip(), "Generated answer is empty."

    # Must receive sources
    assert source_events, "No sources event received."

    sources = source_events[-1].get("sources", [])

    assert sources, "No documents were retrieved."

    # Must receive completion metadata
    assert done_events, "No completion event received."

    assert "sources" in event_types
    assert "done" in event_types

    print("\n========== TEST PASSED ==========")
    print("Answer length:", len(answer))
    print("Sources retrieved:", len(sources))
    print("Events received:", event_types)
