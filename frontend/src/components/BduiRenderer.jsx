import BookProgressCard from "./BookProgressCard";
import PaginatedBookList from "./PaginatedBookList";
import HelpCard from "./HelpCard";
import ErrorBoundary from "./ErrorBoundary";

const MARKDOWN = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g;

function BduiRenderer({ element, onSend, typing = false }) {
  if (!element || !element.type) return null;

  switch (element.type) {
    case "composite":
      return (
        <div className="bdui-composite">
          {(element.elements || []).map((child, i, all) => (
            <ErrorBoundary key={i}>
              <BduiRenderer
                element={child}
                onSend={onSend}
                typing={typing && i === all.length - 1}
              />
            </ErrorBoundary>
          ))}
        </div>
      );

    case "text": {
      const style = typing ? "typing" : element.style || "default";
      const content = element.content || "";
      return (
        <div className={`bdui-text bdui-text--${style}`}>
          {renderMarkdown(typing ? closeMark(content) : content)}
        </div>
      );
    }

    case "book_progress":
      return <BookProgressCard data={element.data || {}} />;

    case "book_list":
      return <PaginatedBookList books={element.books || []} />;

    case "help_card":
      return <HelpCard data={element} onSend={onSend} />;

    case "progress":
      return (
        <div className="bdui-progress">
          <div className="bdui-progress__spinner" />
          <span className="bdui-progress__message">{element.message}</span>
        </div>
      );

    default:
      return null;
  }
}

function closeMark(text) {
  const [mark] = text.replace(MARKDOWN, "").match(/\*+/) || [];
  if (!mark) return text;
  return text.endsWith(mark) ? text.slice(0, -mark.length) : text + mark;
}

// Inline markdown only (**bold**, *italic*, `code`, [links](url)): chat
// messages don't need a full markdown parser.
function renderMarkdown(text) {
  if (!text) return null;

  const lines = text.split("\n");

  return lines.map((line, lineIdx) => {
    const parts = line.split(MARKDOWN);

    const rendered = parts.map((part, i) => {
      if (part.startsWith("**") && part.endsWith("**")) {
        return <strong key={i}>{part.slice(2, -2)}</strong>;
      }
      if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
        return <em key={i}>{part.slice(1, -1)}</em>;
      }
      if (part.startsWith("`") && part.endsWith("`")) {
        return <code key={i} className="inline-code">{part.slice(1, -1)}</code>;
      }
      const linkMatch = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      if (linkMatch) {
        return (
          <a key={i} href={linkMatch[2]} target="_blank" rel="noopener noreferrer">
            {linkMatch[1]}
          </a>
        );
      }
      return <span key={i}>{part}</span>;
    });

    return (
      <span key={lineIdx}>
        {rendered}
        {lineIdx < lines.length - 1 && <br />}
      </span>
    );
  });
}

export default BduiRenderer;
