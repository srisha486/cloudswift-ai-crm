"""Offline opt-in transport smoke test. Separate process only. No real key or HTTP."""
import os
import socket
from unittest.mock import patch


def main():
    from google import genai
    from crm_diagnostics import http_backend, provider_options
    engine = http_backend()
    hits = []

    def reply(self, request):
        hits.append(True)
        return engine.Response(200,request=request,json={"candidates":[
            {"content":{"role":"model","parts":[{"text":"test"}]},"finishReason":"STOP"}]})

    with patch.dict(os.environ,{"CLOUDSWIFT_GEMINI_IPV4":"1","GOOGLE_GENAI_USE_VERTEXAI":"false"}), \
         patch("urllib.request.getproxies", return_value={}), \
         patch.object(socket, "getaddrinfo", side_effect=AssertionError("Unexpected DNS")), \
         patch.object(socket.socket, "connect", side_effect=AssertionError("Unexpected network")):
        options = provider_options()
        transport = options["client_args"]["transport"]
        try:
            with patch.object(transport, "handle_request", reply.__get__(transport)):
                with genai.Client(api_key="test-only", http_options=options) as client:
                    client.models.generate_content(model="gemini-test",contents="test")
        finally:
            transport.close()
    if not hits:
        raise RuntimeError("SDK did not use configured transport")
    print("PASS: SDK used the offline test transport via", engine.__name__)


if __name__ == "__main__":
    main()
