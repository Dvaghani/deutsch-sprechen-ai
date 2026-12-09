export interface LoadingStateProps {
  readonly label?: string;
}

export function LoadingState({ label = "Loading…" }: LoadingStateProps) {
  return (
    <div className="state-box state-box--loading" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <p>{label}</p>
    </div>
  );
}

export interface ErrorStateProps {
  readonly title?: string;
  readonly message: string;
  readonly details?: string | null;
  readonly onRetry?: () => void;
}

export function ErrorState({
  title = "Something went wrong",
  message,
  details,
  onRetry,
}: ErrorStateProps) {
  return (
    <div className="state-box state-box--error" role="alert">
      <h2 className="state-box__title">{title}</h2>
      <p className="state-box__message">{message}</p>
      {details ? <p className="state-box__details">{details}</p> : null}
      {onRetry ? (
        <button type="button" className="btn btn--secondary" onClick={onRetry}>
          Try again
        </button>
      ) : null}
    </div>
  );
}

export interface EmptyStateProps {
  readonly title: string;
  readonly message: string;
}

export function EmptyState({ title, message }: EmptyStateProps) {
  return (
    <div className="state-box state-box--empty" role="status">
      <h2 className="state-box__title">{title}</h2>
      <p className="state-box__message">{message}</p>
    </div>
  );
}
