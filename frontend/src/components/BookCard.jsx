const DATE_LABELS = { 0: "Started tracking", 100: "Completed" };

function BookCard({ book }) {
  const tracked = book.progress_percentage !== undefined;
  return (
    <div className="book-card">
      {book.thumbnail_url && (
        <img src={book.thumbnail_url} alt={book.title} className="book-thumbnail" />
      )}
      <div className="book-info">
        <div className="book-title">{book.title}</div>
        {tracked ? <Progress book={book} /> : <Details book={book} />}
      </div>
    </div>
  );
}

function Progress({ book }) {
  const percent = book.progress_percentage;
  return (
    <>
      <div className="book-authors">{book.authors.join(", ")}</div>
      <div className="progress-bar">
        <div className="progress-fill" style={{ width: `${percent}%` }} />
      </div>
      <div className="progress-text">
        {book.pages_read} of {book.total_pages} pages ({percent}%)
      </div>
      <div className="last-read">
        {DATE_LABELS[percent] ?? "Last read"}:{" "}
        {new Date(book.last_read_date).toLocaleDateString()}
      </div>
    </>
  );
}

function Details({ book }) {
  const { description } = book;
  const long = description?.length > 200;
  return (
    <>
      {book.subtitle && <div className="book-subtitle">{book.subtitle}</div>}
      <div className="book-authors">{book.authors.join(", ")}</div>
      {book.published_date && (
        <div className="book-published">Published: {book.published_date}</div>
      )}
      {book.page_count > 0 && (
        <div className="book-pages">{book.page_count} pages</div>
      )}
      {book.categories?.length > 0 && (
        <div className="book-categories">{book.categories.join(", ")}</div>
      )}
      {description && (
        <div className={`book-description ${long ? "book-description--long" : ""}`}>
          {long ? `${description.slice(0, 200)}...` : description}
        </div>
      )}
    </>
  );
}

export default BookCard;
