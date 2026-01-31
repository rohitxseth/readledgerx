function HelpCard() {
  const supports = [
    "Tracking reading progress",
    "Managing reading lists",
    " providing book summaries",
  ];

  const queries = [
    "Update progress for [Book Name]",
    "Show my reading list",
    "Add [Book Name] to my list",
  ];

  return (
    <div className="help-card">
      <div className="help-section">
        <h3>What I can do</h3>
        <ul>
          {supports.map((item, index) => (
            <li key={index}>{item}</li>
          ))}
        </ul>
      </div>
      <div className="help-section">
        <h3>Query examples</h3>
        <ul>
          {queries.map((query, index) => (
            <li key={index}>{query}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}

export default HelpCard;
