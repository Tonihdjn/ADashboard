import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

// Agent answers are Markdown. Raw HTML stays disabled (react-markdown default), so model output cannot inject markup.
// Citation markers [n] become #cite-n links, rendered as small buttons. Skipped: Markdown links
// "[1](url)", and "[1]: url" link definitions, which only exist at the start of a line.
const CITATION = /\[(\d{1,3})\](?![([])/g;

function linkCitations(text: string) {
  return text.replace(CITATION, (match, n: string, offset: number) => {
    const lineStart = text.lastIndexOf("\n", offset - 1) + 1;
    const definition = text.slice(lineStart, offset).trim() === "" && text[offset + match.length] === ":";
    return definition ? match : `[${n}](#cite-${n})`;
  });
}

export function Markdown({ text, onCite }: { text: string; onCite?: (n: number) => void }) {
  return (
    <div className="md text-[13px] leading-relaxed">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children, node: _node, ...props }) => {
            const cite = href?.startsWith("#cite-") ? Number(href.slice(6)) : null;
            if (cite === null) return <a href={href} {...props} target="_blank" rel="noreferrer">{children}</a>;
            return (
              <button
                type="button"
                onClick={() => onCite?.(cite)}
                disabled={!onCite}
                aria-label={`Source ${cite}`}
                className="cite mx-0.5 inline-grid h-[17px] min-w-[17px] place-items-center rounded-md bg-accent-soft px-1 align-text-top text-[10px] font-semibold text-accent hover:bg-accent hover:text-white"
              >
                {cite}
              </button>
            );
          },
        }}
      >
        {linkCitations(text)}
      </ReactMarkdown>
    </div>
  );
}
