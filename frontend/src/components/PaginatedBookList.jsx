import { useState } from "react";
import BookCard from "./BookCard";

const PAGE_SIZE = 3;

function PaginatedBookList({ books }) {
  const [page, setPage] = useState(1);
  const pages = Math.ceil(books.length / PAGE_SIZE);

  return (
    <div className="bdui-paginated-list">
      {books.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE).map((book, i) => (
        <BookCard key={i} book={book} />
      ))}

      {pages > 1 && (
        <div className="bdui-pagination-controls">
          <button
            className="bdui-pagination-btn"
            onClick={() => setPage(page - 1)}
            disabled={page === 1}
          >
            Previous
          </button>
          <span className="bdui-pagination-info">
            Page {page} of {pages}
          </span>
          <button
            className="bdui-pagination-btn"
            onClick={() => setPage(page + 1)}
            disabled={page === pages}
          >
            Next
          </button>
        </div>
      )}
    </div>
  );
}

export default PaginatedBookList;
