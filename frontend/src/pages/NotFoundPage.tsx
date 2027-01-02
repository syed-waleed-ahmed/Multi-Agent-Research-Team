import { Link } from "react-router";
import { buttonClasses } from "../components/ui/styles";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

export default function NotFoundPage() {
  useDocumentTitle("Page not found");
  return (
    <div className="mx-auto max-w-7xl px-4 py-20 sm:px-6 sm:py-28 lg:px-8">
      <div className="max-w-xl">
        <h1 className="text-[2.25rem] leading-[1.05] font-extrabold tracking-[-0.03em] sm:text-[3rem]">Page not found</h1>
        <p className="mt-4 text-[1.0625rem] leading-7 text-fg-muted">
          The page you are looking for does not exist or has moved. Research links stay valid only while the run is
          kept on the server.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link to="/workspace" className={buttonClasses("primary")}>
            Your workspace
          </Link>
          <Link to="/" className={buttonClasses("secondary")}>
            Back to home
          </Link>
        </div>
      </div>
    </div>
  );
}
