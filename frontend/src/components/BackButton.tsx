import React from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ArrowLeft } from "lucide-react";

interface BackButtonProps {
  className?: string;
}

/**
 * Shared "Back" pill used on every inner page (About, Recent Downloads,
 * Supported Platforms, Settings, How It Works, FAQ, legal pages, Contact).
 * Returns to the previous in-app page when there is history; a page opened
 * directly in a fresh window falls back to Home.
 */
export const BackButton: React.FC<BackButtonProps> = ({ className = "" }) => {
  const navigate = useNavigate();
  const location = useLocation();

  const handleBack = () => {
    if (location.key && location.key !== "default") {
      navigate(-1);
    } else {
      navigate("/");
    }
  };

  return (
    <button
      type="button"
      onClick={handleBack}
      className={`group inline-flex shrink-0 items-center gap-1.5 rounded-full border border-downly-border bg-downly-card/80 px-3 py-1.5 text-xs font-medium text-downly-textSecondary transition-all duration-200 hover:border-downly-accent/45 hover:text-downly-text ${className}`.trim()}
    >
      <ArrowLeft className="h-3.5 w-3.5 transition-transform duration-200 group-hover:-translate-x-0.5" />
      Back
    </button>
  );
};
