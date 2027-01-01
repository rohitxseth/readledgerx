import Icon from "./Icon";

function HelpCard({ data, onSend }) {
  return (
    <div className="bdui-help-card">
      <h2 className="bdui-help-card__title">{data.title}</h2>
      <div className="bdui-help-card__grid">
        {data.features.map(({ icon, title, description, example }) => (
          <div key={title} className="bdui-help-feature">
            <div className="bdui-help-feature__header">
              <span className="bdui-help-feature__icon">
                <Icon name={icon} />
              </span>
              <h3 className="bdui-help-feature__title">{title}</h3>
            </div>
            <p className="bdui-help-feature__desc">{description}</p>
            <button
              type="button"
              className="bdui-help-feature__example"
              onClick={() => onSend(example.replace(/^"|"$/g, ""))}
            >
              <span className="bdui-help-feature__example-label">Try:</span>
              <code className="bdui-help-feature__example-text">{example}</code>
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

export default HelpCard;
