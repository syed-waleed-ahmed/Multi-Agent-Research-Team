import { RotateCcw } from "lucide-react";
import { Component, type ReactNode } from "react";
import { Alert } from "./Alert";
import { Button } from "./Button";

interface RegionBoundaryProps {
  /** What the region shows, for the message: "sources" gives "The sources could not be shown". */
  name: string;
  children: ReactNode;
}

/** Keeps a rendering error inside one region, so the rest of the page stays usable. */
export class RegionBoundary extends Component<RegionBoundaryProps, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override render() {
    if (!this.state.failed) return this.props.children;
    return (
      <Alert
        tone="danger"
        role="alert"
        title={`The ${this.props.name} could not be shown`}
        actions={
          <Button variant="secondary" size="sm" onClick={() => this.setState({ failed: false })}>
            <RotateCcw aria-hidden="true" className="size-4" />
            Try again
          </Button>
        }
      >
        The rest of the page still works. If this happens again, reload the page.
      </Alert>
    );
  }
}
