"use client";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";
export function Markdown({ content }: { content: string }) {
  if (!content) return <span className="text-muted-foreground">Waiting for the first token…</span>;
  return <div className="prose prose-sm max-w-none dark:prose-invert prose-p:my-2 prose-pre:my-2 prose-pre:border prose-pre:bg-[#0d1117] prose-code:font-mono prose-code:text-[0.8em] prose-a:text-primary"><ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeHighlight]}>{content}</ReactMarkdown></div>;
}
