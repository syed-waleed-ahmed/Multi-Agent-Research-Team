/** Put a text made in the browser into the visitor's downloads. */
export function saveFile(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  // The download has its own copy once it has started.
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
