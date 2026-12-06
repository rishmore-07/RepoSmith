import { Component, type ErrorInfo, type ReactNode } from "react";
import { AlertBanner, Button } from "../ui/Primitives";

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends Component<
  { children: ReactNode; onReset?: () => void },
  State
> {
  state: State = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error): State {
    return {
      hasError: true,
      message: error.message || "Unexpected rendering error.",
    };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo): void {
    // Error message captured for recovery UI
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="card">
          <AlertBanner
            tone="bad"
            title="View Recovery Notice"
            message={`A view failed to render cleanly (${this.state.message}). You can recover without losing session state.`}
            action={
              <Button
                size="sm"
                onClick={() => {
                  this.setState({ hasError: false, message: "" });
                  this.props.onReset?.();
                }}
              >
                Recover View
              </Button>
            }
          />
        </div>
      );
    }
    return this.props.children;
  }
}
