interface BookProgressData {
  book_id: string;
  title: string;
  authors: string[];
  total_pages: number;
  pages_read: number;
  progress_percentage: number;
  last_read_date: string;
}

interface BookProgressCardProps {
  data: BookProgressData;
}

function BookProgressCard({ data }: BookProgressCardProps) {
  return (
    <div className="book-progress-card">
      <div className="book-title">{data.title}</div>
      <div className="book-authors">{data.authors.join(", ")}</div>
      <div className="progress-bar">
        <div
          className="progress-fill"
          style={{ width: `${data.progress_percentage}%` }}
        ></div>
      </div>
      <div className="progress-text">
        {data.pages_read} of {data.total_pages} pages
      </div>
      <div className="last-read">
        Last read: {new Date(data.last_read_date).toLocaleDateString()}
      </div>
    </div>
  );
}

export default BookProgressCard;
