import React from "react";
import type { PlatformName } from "../types/media";

export const DownlyLogo: React.FC<{ className?: string }> = ({ className = "h-7 w-7" }) => (
  <img
    src="/downly-logo.webp"
    alt=""
    aria-hidden="true"
    draggable={false}
    width={512}
    height={512}
    className={`${className} shrink-0 rounded-[22%] object-cover shadow-[0_0_18px_rgba(34,211,238,0.28)] ring-1 ring-white/15`}
  />
);

export const YouTubeIcon: React.FC<{ className?: string }> = ({ className = "h-5 w-5" }) => (
  <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
    <path
      d="M22.54 6.42a2.78 2.78 0 0 0-1.94-2C18.88 4 12 4 12 4s-6.88 0-8.6.46a2.78 2.78 0 0 0-1.94 2A29 29 0 0 0 1 11.75a29 29 0 0 0 .46 5.33A2.78 2.78 0 0 0 3.4 19c1.72.46 8.6.46 8.6.46s6.88 0 8.6-.46a2.78 2.78 0 0 0 1.94-2 29 29 0 0 0 .46-5.25 29 29 0 0 0-.46-5.33Z"
      fill="#FF0000"
    />
    <path d="M9.75 15.02V8.48l5.75 3.27-5.75 3.27Z" fill="#FFFFFF" />
  </svg>
);

export const InstagramIcon: React.FC<{ className?: string }> = ({ className = "h-5 w-5" }) => (
  <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
    <defs>
      <linearGradient id="ig-grad" x1="2" y1="22" x2="22" y2="2" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#F58529" />
        <stop offset="50%" stopColor="#DD2A7B" />
        <stop offset="100%" stopColor="#515BD4" />
      </linearGradient>
    </defs>
    <rect x="2" y="2" width="20" height="20" rx="6" fill="url(#ig-grad)" />
    <rect x="5.5" y="5.5" width="13" height="13" rx="3.8" stroke="#FFFFFF" strokeWidth="1.6" />
    <circle cx="12" cy="12" r="3.1" stroke="#FFFFFF" strokeWidth="1.6" />
    <circle cx="16.2" cy="7.8" r="1" fill="#FFFFFF" />
  </svg>
);

export const PinterestIcon: React.FC<{ className?: string }> = ({ className = "h-5 w-5" }) => (
  <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
    <circle cx="12" cy="12" r="10" fill="#E60023" />
    <path
      d="M12.2 6.8c-3.1 0-4.9 2.1-4.9 4.4 0 1.1.6 2.4 1.6 2.8.2.1.3 0 .3-.2l.3-1c0-.1 0-.2-.1-.3-.3-.4-.5-.9-.5-1.5 0-1.6 1.2-3 3.2-3 1.7 0 2.9 1.1 2.9 2.7 0 1.9-1 3.2-2.2 3.2-.7 0-1.2-.6-1-1.3.2-.8.6-1.7.6-2.3 0-.5-.3-1-.9-1-.7 0-1.3.7-1.3 1.7 0 .6.2 1 .2 1l-.9 3.7c-.2.9-.1 2.1 0 2.2 0 .1.1.1.2 0 .1-.1 1-1.3 1.3-2.4l.5-1.9c.3.5 1 .9 1.8.9 2.3 0 3.9-2.1 3.9-4.7 0-2.5-2-4.3-4.9-4.3Z"
      fill="#FFFFFF"
    />
  </svg>
);


export const FacebookIcon: React.FC<{ className?: string }> = ({ className = "h-5 w-5" }) => (
  <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
    <path d="M24 12a12 12 0 1 0-13.875 11.85v-8.38H7.08V12h3.045V9.356c0-3.005 1.79-4.666 4.53-4.666 1.312 0 2.685.234 2.685.234v2.953h-1.512c-1.49 0-1.953.925-1.953 1.874V12h3.324l-.531 3.47h-2.793v8.38A12.002 12.002 0 0 0 24 12Z" fill="#1877F2" />
    <path d="M16.668 15.47 17.2 12h-3.325V9.75c0-.95.464-1.874 1.953-1.874h1.512V4.923s-1.373-.234-2.685-.234c-2.74 0-4.53 1.66-4.53 4.667V12H7.08v3.47h3.045v8.38a12.1 12.1 0 0 0 3.75 0v-8.38h2.793Z" fill="#FFFFFF" />
  </svg>
);

export const TikTokIcon: React.FC<{ className?: string }> = ({ className = "h-5 w-5" }) => (
  <svg viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
    <rect x="1" y="1" width="22" height="22" rx="6" fill="#010101" />
    <path
      d="M16.9 6.1c.35.36.76.67 1.22.89.55.26 1.16.4 1.79.4v2.42a6.3 6.3 0 0 1-1.79-.3 6.4 6.4 0 0 1-1.22-.57v3.62a4.3 4.3 0 1 1-4.3-4.3c.18 0 .36.01.55.04v2.48a1.85 1.85 0 1 0 1.36 1.78V4.3h2.39c.01.75.15 1.43.38 2.02Z"
      fill="#25F4EE"
      transform="translate(-0.45 -0.35)"
    />
    <path
      d="M16.9 6.1c.35.36.76.67 1.22.89.55.26 1.16.4 1.79.4v2.42a6.3 6.3 0 0 1-1.79-.3 6.4 6.4 0 0 1-1.22-.57v3.62a4.3 4.3 0 1 1-4.3-4.3c.18 0 .36.01.55.04v2.48a1.85 1.85 0 1 0 1.36 1.78V4.3h2.39c.01.75.15 1.43.38 2.02Z"
      fill="#FE2C55"
      transform="translate(0.45 0.35)"
    />
    <path
      d="M16.9 6.1c.35.36.76.67 1.22.89.55.26 1.16.4 1.79.4v2.42a6.3 6.3 0 0 1-1.79-.3 6.4 6.4 0 0 1-1.22-.57v3.62a4.3 4.3 0 1 1-4.3-4.3c.18 0 .36.01.55.04v2.48a1.85 1.85 0 1 0 1.36 1.78V4.3h2.39c.01.75.15 1.43.38 2.02Z"
      fill="#FFFFFF"
    />
  </svg>
);

export const PlatformIcon: React.FC<{ platform: PlatformName; className?: string }> = ({
  platform,
  className = "h-5 w-5",
}) => {
  if (platform === "youtube") return <YouTubeIcon className={className} />;
  if (platform === "instagram") return <InstagramIcon className={className} />;
  if (platform === "facebook") return <FacebookIcon className={className} />;
  if (platform === "tiktok") return <TikTokIcon className={className} />;
  return <PinterestIcon className={className} />;
};

export const PLATFORM_META: Record<
  PlatformName,
  { name: string; domains: string[]; badgeClass: string }
> = {
  youtube: {
    name: "YouTube",
    domains: ["youtube.com", "youtu.be", "m.youtube.com"],
    badgeClass: "border-red-500/25 bg-red-500/10 text-red-400",
  },
  instagram: {
    name: "Instagram",
    domains: ["instagram.com", "www.instagram.com"],
    badgeClass: "border-pink-500/25 bg-pink-500/10 text-pink-400",
  },
  pinterest: {
    name: "Pinterest",
    domains: ["pinterest.com", "pin.it"],
    badgeClass: "border-rose-500/25 bg-rose-500/10 text-rose-400",
  },
  facebook: {
    name: "Facebook",
    domains: ["facebook.com", "fb.watch"],
    badgeClass: "border-blue-500/25 bg-blue-500/10 text-blue-400",
  },
  tiktok: {
    name: "TikTok",
    domains: ["tiktok.com", "vm.tiktok.com", "vt.tiktok.com"],
    badgeClass: "border-fuchsia-500/25 bg-fuchsia-500/10 text-fuchsia-400",
  },
};
