import { useState } from "react";
import { sendMessage } from "../services/api";
import { getToken } from "../services/auth";

function BookPreviewCard({ data, onTrackingStarted }) {
  const [isTracking, setIsTracking] = useState(false);
  const [isLoading, setIsLoading] = useState(false);

  const handleStartTracking = async () => {
    setIsLoading(true);
    try {
      const token = getToken();
      if (!token) {
        console.error("No auth token");
        return;
      }

      // Send a message to start tracking this book
      const response = await sendMessage(`Track ${data.title}`, token);

      setIsTracking(true);

      // Notify parent component if callback is provided
      if (onTrackingStarted) {
        onTrackingStarted(response);
      }
    } catch (error) {
      console.error("Failed to start tracking:", error);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="book-preview-card">
      <div className="book-card-content">
        {data.thumbnail_url && (
          <img
            src={data.thumbnail_url}
            alt={data.title}
            className="book-thumbnail"
          />
        )}
        <div className="book-info">
          <div className="book-title">{data.title}</div>
          {data.subtitle && (
            <div className="book-subtitle">{data.subtitle}</div>
          )}
          <div className="book-authors">
            {Array.isArray(data.authors)
              ? data.authors.join(", ")
              : data.authors || "Unknown Author"}
          </div>
          {data.published_date && (
            <div className="book-published">
              Published: {data.published_date}
            </div>
          )}
          {data.page_count > 0 && (
            <div className="book-pages">{data.page_count} pages</div>
          )}
          {data.categories && data.categories.length > 0 && (
            <div className="book-categories">{data.categories.join(", ")}</div>
          )}
          {data.description && (
            <div className="book-description">
              {data.description.length > 200
                ? `${data.description.substring(0, 200)}...`
                : data.description}
            </div>
          )}
          <div className="book-actions">
            <button
              className={`track-btn ${isTracking ? "tracked" : ""}`}
              onClick={handleStartTracking}
              disabled={isLoading || isTracking}
            >
              {isLoading
                ? "Adding..."
                : isTracking
                  ? "✓ Added to Library"
                  : "Start Tracking"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

export default BookPreviewCard;
