import type { Lang } from "./seo";

/** live = running for shops today; early = built and tested, switched on per shop as each platform approves our app. */
export type ChannelStatus = "live" | "early";

export type Channel = {
  key: string;
  name: string;
  status: ChannelStatus;
  does: string[];
  limit?: string;
};

export type BizContent = {
  topNote: string;
  switchLabel: string;
  nav: { channels: string; agent: string; how: string; pricing: string; faq: string };
  statusLabel: Record<ChannelStatus, string>;
  hero: {
    pill: string;
    title: string;
    accent: string;
    lede: string;
    cta: string;
    ctaSecondary: string;
    meta: string;
    boardLabel: string;
    board: { channel: string; text: string; state: string }[];
  };
  problem: { label: string; title: string; items: { title: string; body: string }[] };
  channels: { label: string; title: string; lede: string; items: Channel[]; legend: string };
  agent: { label: string; title: string; lede: string; items: { icon: string; title: string; body: string }[] };
  guardrails: { title: string; points: string[] };
  how: { label: string; title: string; steps: { title: string; body: string }[] };
  pricing: { label: string; title: string; body: string[]; cta: string; fbLink: string };
  early: { title: string; body: string; cta: string; subject: string };
  faq: { label: string; title: string; items: { q: string; a: string }[] };
  final: { title: string; body: string; cta: string };
};

const vi: BizContent = {
  topNote: "Dành cho shop online bán trên nhiều nền tảng",
  switchLabel: "Ngôn ngữ",
  nav: { channels: "Kênh", agent: "Nana làm gì", how: "Cách bắt đầu", pricing: "Bảng giá", faq: "Hỏi đáp" },
  statusLabel: { live: "Đang chạy", early: "Truy cập sớm" },
  hero: {
    pill: "Nana cho doanh nghiệp online đa kênh",
    title: "Một trợ lý AI",
    accent: "cho mọi nơi bạn bán hàng.",
    lede:
      "Khách hỏi trên Messenger, Zalo, TikTok Shop. Đơn rơi về Shopee, Lazada. Mỗi kênh một app, một hộp thư, một file Excel. Nana gom hết về một chỗ: trả lời khách theo đúng thông tin shop, lên đơn chờ bạn duyệt, đồng bộ sản phẩm và tạo vận đơn. Việc nào cần người thật, Nana chuyển cho bạn.",
    cta: "Dùng thử miễn phí",
    ctaSecondary: "Xem các kênh",
    meta: "Bắt đầu với Facebook miễn phí. Các kênh khác mở dần theo duyệt của từng nền tảng.",
    boardLabel: "Ví dụ minh họa: một buổi sáng trong hộp thư Nana",
    board: [
      { channel: "Messenger", text: "Áo khoác dù còn size L không shop?", state: "Nana đã trả lời" },
      { channel: "TikTok Shop", text: "Đơn mới #5821 · 2 sản phẩm", state: "Đã đồng bộ" },
      { channel: "Zalo OA", text: "Mình muốn đổi size đơn hôm qua", state: "Chuyển cho bạn" },
      { channel: "Shopee", text: "Đánh giá 5★: “Giao nhanh, vải đẹp”", state: "Nháp trả lời chờ duyệt" },
    ],
  },
  problem: {
    label: "Vấn đề",
    title: "Bán càng nhiều kênh, càng mất nhiều giờ cho việc lặp lại",
    items: [
      {
        title: "Tin nhắn nằm rải rác",
        body: "Mỗi kênh một hộp thư. Khách hỏi cùng một câu giá ở năm nơi, và câu trả lời chậm nhất là câu làm mất đơn.",
      },
      {
        title: "Đơn hàng phải chép tay",
        body: "Đơn từ inbox ghi vào sổ, đơn từ sàn xem trong Seller Center, rồi gõ lại sang trang vận chuyển.",
      },
      {
        title: "Không biết ai là khách quen",
        body: "Cùng một người mua trên Facebook rồi trên TikTok Shop, nhưng trong máy bạn đó là hai người khác nhau.",
      },
    ],
  },
  channels: {
    label: "Kênh",
    title: "Những kênh Nana kết nối",
    lede:
      "Chúng tôi chỉ dùng API chính thức của từng nền tảng. Mã kết nối cho tất cả các kênh dưới đây đã viết và kiểm thử xong; kênh nào cần nền tảng duyệt ứng dụng thì mở cho shop sau khi được duyệt.",
    legend:
      "“Đang chạy”: dùng được ngay. “Truy cập sớm”: đã làm xong, đang chờ nền tảng duyệt hoặc đang mở cho từng shop. Để lại email, chúng tôi bật cho shop bạn khi sẵn sàng.",
    items: [
      {
        key: "facebook",
        name: "Facebook Page",
        status: "live",
        does: ["Trả lời Messenger và bình luận", "Lên đơn từ hội thoại", "Đăng và hẹn giờ bài", "Bản nháp quảng cáo, luôn tạm dừng"],
      },
      {
        key: "instagram",
        name: "Instagram",
        status: "early",
        does: ["Trả lời tin nhắn và bình luận", "Đăng ảnh và Reels"],
        limit: "Cần tài khoản Business hoặc Creator liên kết với Page.",
      },
      {
        key: "zalo",
        name: "Zalo OA",
        status: "early",
        does: ["Trả lời tin nhắn khách gửi tới OA", "Thông báo đơn qua ZNS (tùy chọn, Zalo tính phí)"],
        limit: "Chỉ Zalo Official Account. Không tự động hóa Zalo cá nhân.",
      },
      {
        key: "threads",
        name: "Threads",
        status: "early",
        does: ["Đăng bài", "Trả lời bình luận công khai"],
        limit: "Threads không có tin nhắn riêng.",
      },
      {
        key: "tiktok_shop",
        name: "TikTok Shop",
        status: "early",
        does: ["Đồng bộ đơn hàng", "Đồng bộ sản phẩm vào dữ liệu shop", "Chat với người mua, bạn tiếp quản bất cứ lúc nào"],
        limit: "Chat cần TikTok duyệt quyền chăm sóc khách hàng.",
      },
      {
        key: "shopee",
        name: "Shopee",
        status: "early",
        does: ["Đồng bộ đơn hàng", "Đồng bộ sản phẩm", "Soạn trả lời đánh giá, bạn duyệt rồi mới đăng"],
        limit: "Không có chat: Shopee không cho bên thứ ba và cấm chatbot trả lời người mua.",
      },
      {
        key: "lazada",
        name: "Lazada",
        status: "early",
        does: ["Đồng bộ đơn hàng", "Đồng bộ sản phẩm", "Chat: Nana soạn nháp, bạn bấm gửi"],
      },
      {
        key: "shipping",
        name: "GHN · GHTK",
        status: "early",
        does: ["Báo phí ship", "Tạo và hủy vận đơn có COD", "Theo dõi trạng thái giao"],
        limit: "Dùng tài khoản hãng vận chuyển của chính shop bạn.",
      },
    ],
  },
  agent: {
    label: "Nana làm gì",
    title: "Phía sau là một trợ lý, không chỉ là một chatbot",
    lede: "Kênh nào cũng đi qua cùng một bộ não, cùng một dữ liệu shop và cùng một hạn mức tin nhắn.",
    items: [
      {
        icon: "📥",
        title: "Một hộp thư cho mọi kênh",
        body: "Tin nhắn và bình luận từ mọi kênh đã kết nối hiện ở một chỗ, có ghi rõ kênh. Bạn trả lời ngay trong Nana.",
      },
      {
        icon: "🧾",
        title: "Một danh sách đơn",
        body: "Đơn lên từ hội thoại và đơn đồng bộ từ sàn nằm chung một danh sách, lọc được theo kênh. Đơn từ chat luôn chờ bạn duyệt.",
      },
      {
        icon: "📚",
        title: "Một bộ dữ liệu shop",
        body: "Sản phẩm, giá, khuyến mãi, chính sách. Sản phẩm từ sàn được thêm vào mà không ghi đè những gì bạn đã sửa tay.",
      },
      {
        icon: "👥",
        title: "Hồ sơ khách và tổng quan kinh doanh",
        body: "Mỗi khách một hồ sơ: lịch sử đơn, ghi chú, nhắc việc. Trang tổng quan cho thấy doanh thu, đơn theo kênh và khách quay lại.",
      },
      {
        icon: "🔁",
        title: "Kịch bản bán hàng và chăm khách",
        body: "Tư vấn và chốt đơn, trả lời theo kịch bản shop, kiểm tra đơn và vận chuyển, đổi trả, nhắc hội thoại bỏ dở, chăm lại khách đã mua.",
      },
      {
        icon: "🚚",
        title: "Từ đơn đến vận đơn",
        body: "Đơn đã duyệt chuyển thành vận đơn GHN hoặc GHTK, địa chỉ được chuẩn hóa, trạng thái giao cập nhật về đơn.",
      },
    ],
  },
  guardrails: {
    title: "Những điều Nana không bao giờ làm",
    points: [
      "Không tự bịa giá. Giá trong câu trả lời phải có trong dữ liệu shop.",
      "Không tự bật quảng cáo hay tăng ngân sách. Mọi quảng cáo được tạo ở trạng thái tạm dừng.",
      "Không gửi tin hàng loạt, không nhắn ngoài khung thời gian nền tảng cho phép.",
      "Không giả lập đăng nhập, không dùng tài khoản cá nhân, không cào dữ liệu.",
      "Không đăng trả lời đánh giá trên sàn khi bạn chưa duyệt.",
    ],
  },
  how: {
    label: "Cách bắt đầu",
    title: "Bắt đầu với một kênh, thêm kênh khi cần",
    steps: [
      { title: "Kết nối Facebook Page", body: "Dùng thử miễn phí, không cần thẻ. Dạy Nana sản phẩm, giá và chính sách, rồi nhắn thử như khách." },
      { title: "Đăng ký kênh tiếp theo", body: "Chọn kênh bạn bán nhiều nhất trong danh sách truy cập sớm. Chúng tôi bật cho shop bạn khi nền tảng đã duyệt." },
      { title: "Bạn duyệt, Nana làm", body: "Mỗi sáng bạn vào duyệt đơn và xử lý những cuộc trò chuyện Nana chuyển lại. Phần lặp lại để Nana lo." },
    ],
  },
  pricing: {
    label: "Bảng giá",
    title: "Dùng chung bảng giá Nana Shop",
    body: [
      "Tặng 300 tin nhắn AI mỗi tháng. Cần thêm thì nạp trước 100đ mỗi tin, từ 50.000đ, không hết hạn. Không có gói tháng. Thanh toán bằng VietQR.",
      "Số tin nhắn AI dùng chung cho mọi kênh. Hiện chưa có phí riêng cho từng kênh.",
    ],
    cta: "Dùng thử miễn phí",
    fbLink: "Xem chi tiết các gói",
  },
  early: {
    title: "Muốn mở kênh khác cho shop bạn?",
    body: "Gửi email cho chúng tôi: tên shop, các kênh bạn đang bán, và khoảng bao nhiêu đơn mỗi ngày.",
    cta: "Đăng ký truy cập sớm",
    subject: "Nana truy cập sớm: đa kênh",
  },
  faq: {
    label: "Hỏi đáp",
    title: "Câu hỏi thường gặp",
    items: [
      {
        q: "Vì sao nhiều kênh đang ở trạng thái “Truy cập sớm”?",
        a: "TikTok Shop, Shopee, Lazada, Instagram, Threads và Zalo đều yêu cầu ứng dụng bên thứ ba được duyệt trước khi kết nối shop thật. Phần mã đã làm xong. Chúng tôi chỉ ghi “Đang chạy” khi shop thật dùng được.",
      },
      {
        q: "Nana có trả lời chat trên Shopee không?",
        a: "Không. Shopee đã ngừng nhận ứng dụng chat của bên thứ ba và cấm chatbot trả lời người mua. Với Shopee, Nana đồng bộ đơn, sản phẩm và soạn trả lời đánh giá để bạn duyệt.",
      },
      {
        q: "Tài khoản của tôi có bị khóa vì dùng bot không?",
        a: "Nana chỉ dùng API chính thức, tôn trọng khung giờ nhắn tin của từng nền tảng và không gửi tin hàng loạt. Không công cụ nào hứa được 100%, nhưng Nana được làm để không đụng vào các điều nền tảng cấm.",
      },
      {
        q: "Dữ liệu khách và mã truy cập được giữ thế nào?",
        a: "Mã truy cập của từng kênh được mã hóa khi lưu và không bao giờ trả ngược ra giao diện. Bạn xuất được danh sách khách và đơn ra CSV, và có thể xóa hồ sơ một khách bất cứ lúc nào.",
      },
      {
        q: "Tôi chỉ bán trên Facebook thì sao?",
        a: "Vẫn dùng được ngay. Trang Nana Shop cho Facebook có đầy đủ tính năng và bảng giá.",
      },
    ],
  },
  final: {
    title: "Bắt đầu từ kênh bạn bán nhiều nhất",
    body: "Kết nối Facebook Page hôm nay, các kênh khác mở dần. Mọi thứ Nana làm, bạn đều xem và duyệt được.",
    cta: "Dùng thử miễn phí",
  },
};

const en: BizContent = {
  topNote: "For online shops that sell on more than one platform",
  switchLabel: "Language",
  nav: { channels: "Channels", agent: "What Nana does", how: "Get started", pricing: "Pricing", faq: "FAQ" },
  statusLabel: { live: "Live", early: "Early access" },
  hero: {
    pill: "Nana for multichannel online businesses",
    title: "One AI agent",
    accent: "for every place you sell.",
    lede:
      "Customers ask on Messenger, Zalo and TikTok Shop. Orders land in Shopee and Lazada. Every channel has its own app, its own inbox and its own spreadsheet. Nana brings it into one place: it answers from your shop info, drafts orders for you to approve, syncs your products and books shipping. Anything that needs a person comes back to you.",
    cta: "Try it free",
    ctaSecondary: "See the channels",
    meta: "Start free with Facebook. Other channels open as each platform approves the app.",
    boardLabel: "Illustration: one morning in the Nana inbox",
    board: [
      { channel: "Messenger", text: "Do you still have the windbreaker in L?", state: "Nana replied" },
      { channel: "TikTok Shop", text: "New order #5821 · 2 items", state: "Synced" },
      { channel: "Zalo OA", text: "Can I swap the size on yesterday's order?", state: "Handed to you" },
      { channel: "Shopee", text: "5★ review: “Fast delivery, great fabric”", state: "Reply drafted, needs approval" },
    ],
  },
  problem: {
    label: "The problem",
    title: "Every new channel adds hours of the same work",
    items: [
      {
        title: "Messages are everywhere",
        body: "Each channel has its own inbox. The same price question arrives in five places, and the slowest answer is the one that loses the sale.",
      },
      {
        title: "Orders get retyped",
        body: "Chat orders go into a notebook, marketplace orders live in Seller Center, and both get typed again into the courier's site.",
      },
      {
        title: "Regulars look like strangers",
        body: "The same person buys on Facebook and then on TikTok Shop, and your records show two different customers.",
      },
    ],
  },
  channels: {
    label: "Channels",
    title: "Where Nana connects",
    lede:
      "Official platform APIs only. The connection code for every channel below is written and tested; channels that need the platform to approve our app are switched on for shops once that approval comes through.",
    legend:
      "“Live” works today. “Early access” is built and waiting on platform approval or being opened shop by shop. Leave your email and we will switch it on for you when it is ready.",
    items: [
      {
        key: "facebook",
        name: "Facebook Page",
        status: "live",
        does: ["Replies to Messenger and comments", "Turns chats into orders", "Posts and schedules", "Ad drafts, always paused"],
      },
      {
        key: "instagram",
        name: "Instagram",
        status: "early",
        does: ["Replies to DMs and comments", "Publishes images and Reels"],
        limit: "Needs a Business or Creator account linked to your Page.",
      },
      {
        key: "zalo",
        name: "Zalo OA",
        status: "early",
        does: ["Replies to messages sent to your OA", "Order notices via ZNS (optional, billed by Zalo)"],
        limit: "Zalo Official Account only. No personal Zalo automation.",
      },
      {
        key: "threads",
        name: "Threads",
        status: "early",
        does: ["Publishes posts", "Replies to comments in public"],
        limit: "Threads has no private messages.",
      },
      {
        key: "tiktok_shop",
        name: "TikTok Shop",
        status: "early",
        does: ["Order sync", "Product sync into your shop info", "Buyer chat, with human takeover any time"],
        limit: "Chat needs TikTok to approve customer-service access.",
      },
      {
        key: "shopee",
        name: "Shopee",
        status: "early",
        does: ["Order sync", "Product sync", "Drafts review replies that you approve before they post"],
        limit: "No chat: Shopee closed its chat API to third parties and bans chatbot replies to buyers.",
      },
      {
        key: "lazada",
        name: "Lazada",
        status: "early",
        does: ["Order sync", "Product sync", "Chat: Nana drafts, you press send"],
      },
      {
        key: "shipping",
        name: "GHN · GHTK",
        status: "early",
        does: ["Shipping quotes", "Create and cancel waybills with COD", "Delivery tracking"],
        limit: "Uses your shop's own courier account.",
      },
    ],
  },
  agent: {
    label: "What Nana does",
    title: "An agent behind every channel, not just a chatbot",
    lede: "Every channel goes through the same brain, the same shop info and the same monthly reply allowance.",
    items: [
      {
        icon: "📥",
        title: "One inbox",
        body: "Messages and comments from every connected channel in one list, each marked with where it came from. Reply from inside Nana.",
      },
      {
        icon: "🧾",
        title: "One order list",
        body: "Orders drafted from chats and orders synced from marketplaces sit in the same list, filterable by channel. Chat orders always wait for your approval.",
      },
      {
        icon: "📚",
        title: "One set of shop info",
        body: "Products, prices, promotions, policies. Marketplace products are merged in without overwriting anything you edited by hand.",
      },
      {
        icon: "👥",
        title: "Customer records and a business overview",
        body: "One profile per customer with order history, notes and reminders. The dashboard shows revenue, orders by channel and repeat buyers.",
      },
      {
        icon: "🔁",
        title: "Sales and care playbooks",
        body: "Consult and close, answer from your scripts, check order and delivery status, handle returns, nudge stalled chats, win back past buyers.",
      },
      {
        icon: "🚚",
        title: "From order to waybill",
        body: "An approved order becomes a GHN or GHTK waybill, the address is cleaned up, and delivery status flows back to the order.",
      },
    ],
  },
  guardrails: {
    title: "What Nana will never do",
    points: [
      "Make up a price. Any price in a reply has to come from your shop info.",
      "Turn on ads or raise a budget. Every ad is created paused.",
      "Send bulk messages, or message outside the window a platform allows.",
      "Fake a login, use a personal account or scrape data.",
      "Post a marketplace review reply you have not approved.",
    ],
  },
  how: {
    label: "Get started",
    title: "Start with one channel, add more when you need them",
    steps: [
      { title: "Connect your Facebook Page", body: "Free, no card. Teach Nana your products, prices and policies, then message it like a customer would." },
      { title: "Ask for your next channel", body: "Pick the channel you sell on most from the early access list. We switch it on for your shop once the platform has approved the app." },
      { title: "You approve, Nana does the rest", body: "Each morning you approve orders and pick up the chats Nana handed over. The repetitive part is Nana's job." },
    ],
  },
  pricing: {
    label: "Pricing",
    title: "Same pricing as Nana Shop",
    body: [
      "300 free AI replies every month. Beyond that, prepay 100 VND per reply, from 50,000 VND, with no expiry. There is no monthly plan. Paid by VietQR bank transfer.",
      "The AI reply allowance is shared across all channels. There is no per-channel fee today.",
    ],
    cta: "Try it free",
    fbLink: "See plan details",
  },
  early: {
    title: "Want another channel switched on?",
    body: "Email us your shop name, the channels you sell on and roughly how many orders you get a day.",
    cta: "Request early access",
    subject: "Nana early access: multichannel",
  },
  faq: {
    label: "FAQ",
    title: "Common questions",
    items: [
      {
        q: "Why are most channels marked “Early access”?",
        a: "TikTok Shop, Shopee, Lazada, Instagram, Threads and Zalo all require third-party apps to be approved before real shops can connect. The code is done. We only mark a channel “Live” when real shops can use it.",
      },
      {
        q: "Does Nana answer Shopee chat?",
        a: "No. Shopee stopped accepting third-party chat apps and its terms ban chatbot replies to buyers. On Shopee, Nana syncs orders and products and drafts review replies for you to approve.",
      },
      {
        q: "Will my accounts get banned for using a bot?",
        a: "Nana uses official APIs only, respects each platform's messaging window and has no bulk messaging. No tool can promise 100%, but Nana is built to stay clear of what the platforms prohibit.",
      },
      {
        q: "How are customer data and access tokens handled?",
        a: "Each channel's access token is encrypted at rest and never sent back to the browser. You can export customers and orders to CSV and erase any customer's record at any time.",
      },
      {
        q: "I only sell on Facebook. Is this for me?",
        a: "Yes, and you can start today. The Nana Shop page for Facebook covers the full feature list and pricing.",
      },
    ],
  },
  final: {
    title: "Start with the channel you sell on most",
    body: "Connect your Facebook Page today, and add other channels as they open. You can see and approve everything Nana does.",
    cta: "Try it free",
  },
};

export const BIZ_CONTENT: Record<Lang, BizContent> = { vi, en };
