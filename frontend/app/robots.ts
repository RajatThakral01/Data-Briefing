import type { MetadataRoute } from "next";

/** Reports are private to whoever uploaded the file, and the style guide is for the design system only. */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: { userAgent: "*", allow: "/", disallow: ["/report/", "/styleguide"] },
  };
}
