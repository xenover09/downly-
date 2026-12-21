import React, { useEffect } from "react";
import { Link, useLocation } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import {
  ArrowRight,
  BookOpen,
  Lock,
  MessageCircle,
  Scale,
  ShieldCheck,
} from "lucide-react";
import { PageHeader } from "../components/PageHeader";

export const ContactPage: React.FC = () => {
  const prefersReducedMotion = useReducedMotion();
  const location = useLocation();

  useEffect(() => {
    if (location.hash) {
      const target = document.getElementById(location.hash.slice(1));
      target?.scrollIntoView?.({
        behavior: prefersReducedMotion ? "auto" : "smooth",
        block: "start",
      });
    } else {
      window.scrollTo?.({ top: 0 });
    }
  }, [location.hash, location.pathname, prefersReducedMotion]);

  return (
    <div className="mx-auto max-w-3xl px-4 py-10 sm:px-6 sm:py-14">
      <PageHeader
        eyebrow="Support"
        title="Contact & Copyright Takedown"
        description="DOWNLY is a learning project for previewing and downloading public media from supported platforms. It never hosts or stores media files permanently."
        icon={<MessageCircle className="h-3.5 w-3.5" />}
      >
        <div className="mt-5 flex flex-wrap gap-2">
          {[
            { icon: ShieldCheck, label: "No permanent media hosting" },
            { icon: Lock, label: "No tracking" },
          ].map(({ icon: Icon, label }) => (
            <span
              key={label}
              className="inline-flex items-center gap-1.5 rounded-full border border-downly-border bg-downly-bg/50 px-3 py-1.5 text-xs font-medium text-downly-textSecondary"
            >
              <Icon className="h-3.5 w-3.5 text-downly-cyan" />
              {label}
            </span>
          ))}
        </div>
      </PageHeader>

      <div className="mt-6 space-y-4">
        <motion.section
          id="contact"
          initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 10 }}
          animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
          transition={{ duration: 0.25 }}
          className="scroll-mt-24 rounded-3xl border border-downly-border bg-downly-card p-6 shadow-downly-card sm:p-7"
        >
          <div className="flex items-center gap-3">
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-2xl border border-downly-accent/25 bg-downly-accent/10 text-downly-accent">
              <MessageCircle className="h-5 w-5" />
            </span>
            <h2 className="text-lg font-semibold tracking-tight text-downly-text">Contact</h2>
          </div>
          <p className="mt-3 text-sm leading-relaxed text-downly-textSecondary">
            This learning build does not operate a monitored support inbox or publish a contact
            email. For questions about how previews and downloads work, supported platforms, or
            privacy, see the{" "}
            <Link
              to="/faq"
              className="font-medium text-downly-accent underline-offset-2 hover:underline"
            >
              FAQ
            </Link>
            .
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link to="/faq" className="btn-secondary min-h-[38px] px-3.5 py-1.5 text-xs">
              Browse FAQ
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <Link to="/privacy" className="btn-secondary min-h-[38px] px-3.5 py-1.5 text-xs">
              Privacy Policy
            </Link>
            <Link to="/terms" className="btn-secondary min-h-[38px] px-3.5 py-1.5 text-xs">
              Terms of Service
            </Link>
          </div>
        </motion.section>

        <motion.section
          id="takedown"
          initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 10 }}
          animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0 }}
          transition={{ duration: 0.25, delay: 0.05 }}
          className="scroll-mt-24 rounded-3xl border border-downly-border bg-downly-card p-6 shadow-downly-card sm:p-7"
        >
          <div className="flex items-center gap-3">
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-2xl border border-downly-cyan/25 bg-downly-cyan/10 text-downly-cyan">
              <Scale className="h-5 w-5" />
            </span>
            <h2 className="text-lg font-semibold tracking-tight text-downly-text">
              Copyright &amp; Takedown Requests
            </h2>
          </div>
          <div className="mt-3 space-y-3 text-sm leading-relaxed text-downly-textSecondary">
            <p>
              DOWNLY does not permanently host, store, or distribute media files. Preview cards show
              public metadata and thumbnails from each platform, and any download is a temporary
              copy streamed to your browser and removed from the server after delivery.
            </p>
            <p>
              If you own content and want its preview removed, delete or restrict the original post
              (or disable embedding) on the platform. Once a post is private, deleted, or no longer
              embeddable, DOWNLY can no longer preview or download it. For other copyright concerns,
              contact the platform hosting the content. No dedicated takedown email is published for
              this learning build.
            </p>
          </div>
          <div className="mt-4 flex items-start gap-2.5 rounded-2xl border border-downly-border bg-downly-bgSecondary/60 p-3.5 text-xs leading-relaxed text-downly-textSecondary">
            <BookOpen className="mt-0.5 h-4 w-4 shrink-0 text-downly-cyan" />
            <p>
              Tip: disabling embedding or deleting the original post is usually the fastest way to
              stop third-party previews and downloads.
            </p>
          </div>
        </motion.section>
      </div>
    </div>
  );
};
