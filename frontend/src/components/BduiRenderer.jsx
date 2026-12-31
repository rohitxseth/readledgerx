import BookCard from "./BookCard";
import PaginatedBookList from "./PaginatedBookList";
import HelpCard from "./HelpCard";
import ErrorBoundary from "./ErrorBoundary";

const MARKDOWN = /(\*\*[^*]+\*\*|\*[^*]+\*)/g;

function BduiRenderer({ element, onSend, typing = false }) {
  switch (element.type) {
    case "composite":
      return (
        <div className="bdui-composite">
          {element.elements.map((child, i, all) => (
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
      const style = typing ? "typing" : element.style;
      return (
        <div className={`bdui-text bdui-text--${style}`}>
          {renderMarkdown(typing ? closeMark(element.content) : element.content)}
        </div>
      );
    }

    case "book_progress":
      return <BookCard book={element.data} />;

    case "book_list":
      return <PaginatedBookList books={element.books} />;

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

function renderMarkdown(text) {
  return text.split(MARKDOWN).map((part, i) => {
    if (i % 2 === 0) return part;
    return part.startsWith("**") ? (
      <strong key={i}>{part.slice(2, -2)}</strong>
    ) : (
      <em key={i}>{part.slice(1, -1)}</em>
    );
  });
}

export default BduiRenderer;
