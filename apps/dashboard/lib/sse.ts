export type SseEvent = { event: string; data: string };

export function createSseParser(onEvent: (event: SseEvent) => void) {
  let buffer = "";
  return {
    push(chunk: string) {
      buffer = buffer.replace(/\r\n/g, "\n") + chunk;
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const raw = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        if (raw.trim()) parseBlock(raw, onEvent);
        boundary = buffer.indexOf("\n\n");
      }
    },
    flush() {
      if (buffer.trim()) parseBlock(buffer, onEvent);
      buffer = "";
    },
  };
}

function parseBlock(raw: string, onEvent: (event: SseEvent) => void) {
  let event = "message";
  const data: string[] = [];
  for (const line of raw.split("\n")) {
    if (line.startsWith(":")) continue;
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
  }
  if (data.length) onEvent({ event, data: data.join("\n") });
}
