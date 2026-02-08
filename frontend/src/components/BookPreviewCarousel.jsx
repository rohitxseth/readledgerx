import { useState } from "react";
import BookPreviewCard from "./BookPreviewCard";
import "../styles/main.css"; // Ensure styles are available

function BookPreviewCarousel({ books, onTrackingStarted }) {
  const [currentIndex, setCurrentIndex] = useState(0);

  if (!books || books.length === 0) return null;

  const currentBook = books[currentIndex];
  const totalBooks = books.length;

  const handleNext = () => {
    setCurrentIndex((prev) => (prev + 1) % totalBooks);
  };

  const handlePrev = () => {
    setCurrentIndex((prev) => (prev - 1 + totalBooks) % totalBooks);
  };

  return (
    <div className="book-carousel-container">
      <div className="carousel-content">
        <BookPreviewCard
          data={currentBook}
          onTrackingStarted={onTrackingStarted}
        />
      </div>

      {totalBooks > 1 && (
        <div className="carousel-controls">
          <button onClick={handlePrev} className="carousel-btn prev-btn">
            ←
          </button>
          <span className="carousel-indicator">
            {currentIndex + 1} of {totalBooks}
          </span>
          <button onClick={handleNext} className="carousel-btn next-btn">
            →
          </button>
        </div>
      )}
    </div>
  );
}

export default BookPreviewCarousel;
