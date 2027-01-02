const plain = (text: string) => text.replace(/[\\*_`]/g, "").replace(/\s+/g, " ").trim().toLowerCase();

/** The report without its title where that is the topic, which the page shows already. */
export function withoutTitle(markdown: string, topic: string): string {
  const [line = "", ...rest] = markdown.trimStart().split("\n");
  const title = /^#\s+(.+?)\s*#*$/.exec(line.trimEnd())?.[1];
  return title && plain(title) === plain(topic) ? rest.join("\n").trimStart() : markdown;
}
