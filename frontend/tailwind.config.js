/** Design tokens taken from the Google Stitch screens (union of all pages). */
module.exports = {
  content: ["../templates/**/*.html", "../static/js/**/*.js"],
  theme: { extend: {
  "colors": {
    "pure-white": "#FFFFFF",
    "surface-field": "#F8F9FA",
    "divider-hairline": "#EAEAEA",
    "border-hairline": "#E5E7EB",
    "border-dashed": "#D1D5DB",
    "ink-charcoal": "#111111",
    "muted-gray": "#6B7280",
    "olive-sage": "#4D6B3C",
    "olive-sage-dark": "#3D572E",
    "hover-subtle": "#F3F4F6",
    "canvas-soft": "#F8F9FA",
    "olive-tint": "#EFF4EC",
    "reject-ink": "#991B1B",
    "reject-border": "#E5C5C5",
    "reject-tint": "#FEF2F2",
    "canvas-offwhite": "#F7F8F7",
    "cat-sage": "#F4F7F2",
    "brand-green": "#55963E",
    "brand-green-solid": "#42792F",
    "brand-green-hover": "#366526",
    "brand-green-ink": "#3B6E29",
    "soft-sage": "#E6F0E2",
    "soft-sage-ink": "#264B1A",
    "ink-dark": "#181D13",
    "muted-ink": "#5C6458",
    "border-subtle": "#ECEEEB",
    "icon-circle-bg": "#F7F8F7",
    "sage-pill": "#F4F7F2",
    "glass-white": "rgba(255, 255, 255, 0.88)",
    "glass-white-hover": "rgba(255, 255, 255, 0.96)",
    "map-ground": "#F3F2EE",
    "olive-ring": "#DCE5D7",
    "olive-divider": "rgba(255, 255, 255, 0.22)",
    "olive-border": "#DCE5D7",
    "olive-muted": "rgba(255, 255, 255, 0.16)",
    "surface-subtle": "#F3F4F6",
    "toggle-off": "#D1D5DB",
    "viewfinder-black": "#111111",
    "viewfinder-hover": "rgba(255, 255, 255, 0.12)"
  },
  "fontFamily": {
    "sans": [
      "\"Inter\"",
      "-apple-system",
      "BlinkMacSystemFont",
      "sans-serif"
    ],
    "headline": [
      "\"Plus Jakarta Sans\"",
      "sans-serif"
    ],
    "body": [
      "\"DM Sans\"",
      "sans-serif"
    ],
    "label": [
      "\"DM Sans\"",
      "sans-serif"
    ]
  },
  "fontSize": {
      "headline-sheet": ["24px", {"lineHeight": "30px", "letterSpacing": "-0.4px", "fontWeight": "700"}],
      "headline-lg-mobile": ["26px", {"lineHeight": "32px", "letterSpacing": "-0.4px", "fontWeight": "700"}],
    "nav-title": [
      "17px",
      {
        "lineHeight": "22px",
        "letterSpacing": "-0.3px",
        "fontWeight": "600"
      }
    ],
    "field-label": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "500"
      }
    ],
    "field-input": [
      "15px",
      {
        "lineHeight": "20px",
        "fontWeight": "500"
      }
    ],
    "chip-label": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "500"
      }
    ],
    "hint-sm": [
      "12px",
      {
        "lineHeight": "16px",
        "fontWeight": "400"
      }
    ],
    "cta-label": [
      "15px",
      {
        "lineHeight": "20px",
        "fontWeight": "600"
      }
    ],
    "tab-label": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "600"
      }
    ],
    "card-title": [
      "16px",
      {
        "lineHeight": "22px",
        "letterSpacing": "-0.2px",
        "fontWeight": "700"
      }
    ],
    "card-sub": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "500"
      }
    ],
    "detail-row": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "400"
      }
    ],
    "coord-sm": [
      "11px",
      {
        "lineHeight": "14px",
        "fontWeight": "500"
      }
    ],
    "btn-action": [
      "13px",
      {
        "lineHeight": "16px",
        "fontWeight": "600"
      }
    ],
    "badge-sm": [
      "12px",
      {
        "lineHeight": "16px",
        "fontWeight": "600"
      }
    ],
    "location-lg": [
      "16px",
      {
        "lineHeight": "20px",
        "letterSpacing": "-0.3px",
        "fontWeight": "800"
      }
    ],
    "banner-lg": [
      "22px",
      {
        "lineHeight": "26px",
        "letterSpacing": "-0.5px",
        "fontWeight": "800"
      }
    ],
    "section-md": [
      "18px",
      {
        "lineHeight": "22px",
        "letterSpacing": "-0.4px",
        "fontWeight": "800"
      }
    ],
    "price-md": [
      "15px",
      {
        "lineHeight": "18px",
        "letterSpacing": "-0.2px",
        "fontWeight": "800"
      }
    ],
    "price-strike": [
      "12px",
      {
        "lineHeight": "16px",
        "fontWeight": "500"
      }
    ],
    "body-sm": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "400"
      }
    ],
    "label-md": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "600"
      }
    ],
    "label-sm": [
      "12px",
      {
        "lineHeight": "16px",
        "fontWeight": "600"
      }
    ],
    "label-xs": [
      "11px",
      {
        "lineHeight": "14px",
        "fontWeight": "500"
      }
    ],
    "headline-editorial": [
      "24px",
      {
        "lineHeight": "30px",
        "letterSpacing": "-0.5px",
        "fontWeight": "700"
      }
    ],
    "price-xl": [
      "28px",
      {
        "lineHeight": "32px",
        "letterSpacing": "-0.6px",
        "fontWeight": "800"
      }
    ],
    "price-strike-md": [
      "16px",
      {
        "lineHeight": "20px",
        "fontWeight": "500"
      }
    ],
    "label-lg": [
      "14px",
      {
        "lineHeight": "18px",
        "fontWeight": "700"
      }
    ],
    "headline-bar": [
      "20px",
      {
        "lineHeight": "26px",
        "letterSpacing": "-0.3px",
        "fontWeight": "800"
      }
    ],
    "total-lg": [
      "20px",
      {
        "lineHeight": "26px",
        "letterSpacing": "-0.3px",
        "fontWeight": "800"
      }
    ],
    "item-title": [
      "14px",
      {
        "lineHeight": "18px",
        "letterSpacing": "-0.2px",
        "fontWeight": "700"
      }
    ],
    "body-md": [
      "14px",
      {
        "lineHeight": "20px",
        "fontWeight": "500"
      }
    ],
    "bar-text": [
      "14px",
      {
        "lineHeight": "20px",
        "fontWeight": "500"
      }
    ],
    "card-meta": [
      "12px",
      {
        "lineHeight": "16px",
        "fontWeight": "400"
      }
    ],
    "price-bold": [
      "16px",
      {
        "lineHeight": "20px",
        "fontWeight": "700"
      }
    ],
    "pin-price": [
      "12px",
      {
        "lineHeight": "16px",
        "fontWeight": "700"
      }
    ],
    "pin-price-active": [
      "13px",
      {
        "lineHeight": "17px",
        "fontWeight": "700"
      }
    ],
    "btn-sm": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "600"
      }
    ],
    "nav-label": [
      "11px",
      {
        "lineHeight": "14px",
        "fontWeight": "500"
      }
    ],
    "store-head": [
      "15px",
      {
        "lineHeight": "21px",
        "letterSpacing": "-0.2px",
        "fontWeight": "600"
      }
    ],
    "order-id": [
      "18px",
      {
        "lineHeight": "24px",
        "letterSpacing": "0.02em",
        "fontWeight": "600"
      }
    ],
    "total-price": [
      "20px",
      {
        "lineHeight": "24px",
        "letterSpacing": "-0.4px",
        "fontWeight": "700"
      }
    ],
    "row-item": [
      "15px",
      {
        "lineHeight": "22px",
        "fontWeight": "400"
      }
    ],
    "row-price": [
      "15px",
      {
        "lineHeight": "22px",
        "fontWeight": "500"
      }
    ],
    "status-olive": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "500"
      }
    ],
    "caption-quiet": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "400"
      }
    ],
    "nav-link": [
      "14px",
      {
        "lineHeight": "20px",
        "fontWeight": "500"
      }
    ],
    "user-name": [
      "17px",
      {
        "lineHeight": "22px",
        "letterSpacing": "-0.3px",
        "fontWeight": "600"
      }
    ],
    "user-email": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "400"
      }
    ],
    "impact-label": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "500"
      }
    ],
    "impact-figure": [
      "34px",
      {
        "lineHeight": "40px",
        "letterSpacing": "-0.8px",
        "fontWeight": "700"
      }
    ],
    "impact-sub": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "500"
      }
    ],
    "section-head": [
      "15px",
      {
        "lineHeight": "20px",
        "letterSpacing": "-0.2px",
        "fontWeight": "600"
      }
    ],
    "row-title": [
      "15px",
      {
        "lineHeight": "20px",
        "fontWeight": "500"
      }
    ],
    "row-meta": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "400"
      }
    ],
    "row-kg": [
      "14px",
      {
        "lineHeight": "20px",
        "fontWeight": "600"
      }
    ],
    "store-name": [
      "18px",
      {
        "lineHeight": "24px",
        "letterSpacing": "-0.3px",
        "fontWeight": "800"
      }
    ],
    "impact-lg": [
      "24px",
      {
        "lineHeight": "30px",
        "letterSpacing": "-0.5px",
        "fontWeight": "800"
      }
    ],
    "section-title": [
      "16px",
      {
        "lineHeight": "22px",
        "letterSpacing": "-0.2px",
        "fontWeight": "700"
      }
    ],
    "order-head": [
      "18px",
      {
        "lineHeight": "24px",
        "letterSpacing": "-0.3px",
        "fontWeight": "700"
      }
    ],
    "impact-olive": [
      "13px",
      {
        "lineHeight": "18px",
        "fontWeight": "500"
      }
    ]
  },
  "borderRadius": {
    "sharp": "12px",
    "tab": "9px",
    "card": "16px",
    "btn-sm": "8px",
    "card-sm": "12px",
    "full": "9999px",
    "metric": "10px",
    "loc": "14px",
    "photo": "24px",
    "cta-pill": "24px",
    "card-outer": "28px",
    "basket-item": "18px",
    "thumb": "12px",
    "sheet": "20px"
  },
  "spacing": {
    "page-x": "20px",
    "gutter-xs": "4px",
    "gutter-sm": "8px",
    "gutter-md": "16px",
    "gutter-lg": "20px"
  },
  "boxShadow": {}
} },
  plugins: [require("@tailwindcss/forms"), require("@tailwindcss/container-queries")],
};
