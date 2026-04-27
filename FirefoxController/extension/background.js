var ws = null;
var captureActive = false;
var dataPort = 0;
var reconnectTimer = null;

function loadConfig() {
  var xhr = new XMLHttpRequest();
  xhr.open("GET", chrome.runtime.getURL("config.json"), false);
  try {
    xhr.send();
    if (xhr.status === 200) {
      var config = JSON.parse(xhr.responseText);
      dataPort = config.port || 0;
    }
  } catch (e) {
    // config.json not found — extension will idle
  }
}

function connectWebSocket() {
  if (!dataPort) return;

  try {
    ws = new WebSocket("ws://127.0.0.1:" + dataPort);
  } catch (e) {
    scheduleReconnect();
    return;
  }

  ws.onopen = function () {
    ws.send(JSON.stringify({ type: "ready" }));
    startCapture();
  };

  ws.onclose = function () {
    stopCapture();
    scheduleReconnect();
  };

  ws.onerror = function () {
    // onclose will fire after this
  };

  ws.onmessage = function (event) {
    try {
      var msg = JSON.parse(event.data);
      if (msg.type === "start_capture") startCapture();
      else if (msg.type === "stop_capture") stopCapture();
    } catch (e) {}
  };
}

function scheduleReconnect() {
  if (reconnectTimer) clearTimeout(reconnectTimer);
  reconnectTimer = setTimeout(function () {
    reconnectTimer = null;
    connectWebSocket();
  }, 2000);
}

function startCapture() {
  if (captureActive) return;
  captureActive = true;
  chrome.webRequest.onHeadersReceived.addListener(
    captureResponse,
    { urls: ["<all_urls>"] },
    ["blocking", "responseHeaders"]
  );
}

function stopCapture() {
  if (!captureActive) return;
  captureActive = false;
  chrome.webRequest.onHeadersReceived.removeListener(captureResponse);
}

function captureResponse(details) {
  if (!details.url || !details.url.startsWith("http")) return;

  var filter;
  try {
    filter = chrome.webRequest.filterResponseData(details.requestId);
  } catch (e) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "error", message: "filterResponseData failed: " + e.message, url: details.url }));
    }
    return;
  }
  var chunks = [];

  filter.ondata = function (event) {
    chunks.push(event.data);
    filter.write(event.data);
  };

  filter.onstop = function () {
    filter.disconnect();

    var totalLength = 0;
    for (var i = 0; i < chunks.length; i++) {
      totalLength += chunks[i].byteLength;
    }
    var combined = new Uint8Array(totalLength);
    var offset = 0;
    for (var i = 0; i < chunks.length; i++) {
      combined.set(new Uint8Array(chunks[i]), offset);
      offset += chunks[i].byteLength;
    }

    var mimetype = "";
    if (details.responseHeaders) {
      for (var i = 0; i < details.responseHeaders.length; i++) {
        if (details.responseHeaders[i].name.toLowerCase() === "content-type") {
          mimetype = details.responseHeaders[i].value;
          break;
        }
      }
    }

    if (ws && ws.readyState === WebSocket.OPEN) {
      var metadata = {
        type: "response",
        url: details.url,
        mimetype: mimetype,
        status: details.statusCode,
        tab_id: details.tabId,
        body_length: totalLength,
      };
      try {
        ws.send(JSON.stringify(metadata));
        ws.send(combined.buffer);
      } catch (e) {
        // WebSocket closed — data lost, will reconnect
      }
    }
  };

  filter.onerror = function () {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "error", message: "StreamFilter error", url: details.url }));
    }
    filter.disconnect();
  };
}

loadConfig();
connectWebSocket();
