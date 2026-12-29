import type { Lang } from "./seo";

export type Feature = { icon: string; title: string; body: string; tag?: string };
export type Plan = {
  id: "free" | "pro" | "business";
  name: string;
  price: string;
  period: string;
  replies: string;
  perks: string[];
  cta: string;
  featured?: boolean;
};

export type Content = {
  langName: string;
  switchLabel: string;
  skipNote: string;
  nav: { features: string; how: string; pricing: string; trust: string; faq: string };
  hero: {
    pill: string;
    title: string;
    accent: string;
    lede: string;
    cta: string;
    ctaSecondary: string;
    meta: string;
    demoLabel: string;
    demo: { customer: string; bot: string; order: string; orderNote: string };
  };
  features: { label: string; title: string; lede: string; items: Feature[]; soon: string };
  safety: { title: string; body: string; points: string[] };
  how: { label: string; title: string; steps: { title: string; body: string }[] };
  pricing: { label: string; title: string; lede: string; plans: Plan[]; notes: string[] };
  trust: { label: string; title: string; lede: string; items: { title: string; body: string }[]; linksLabel: string; disclaimer: string };
  faq: { label: string; title: string; items: { q: string; a: string }[] };
  final: { title: string; body: string; cta: string };
  links: { privacy: string; terms: string; deletion: string; support: string };
};

const vi: Content = {
  langName: "Tiếng Việt",
  switchLabel: "Ngôn ngữ",
  skipNote: "Dành cho chủ shop bán hàng trên Facebook",
  nav: { features: "Tính năng", how: "Cách hoạt động", pricing: "Bảng giá", trust: "An toàn & tuân thủ", faq: "Hỏi đáp" },
  hero: {
    pill: "Trợ lý online cho shop Facebook",
    title: "Nana trực Page,",
    accent: "trả lời khách và gom đơn giúp bạn.",
    lede:
      "Khách nhắn Messenger lúc nửa đêm, comment “giá nhiêu shop?” dồn cả chục cái, đơn thì chép tay từ inbox. Nana trả lời theo đúng thông tin shop bạn đã dạy, gom thông tin khách thành đơn chờ bạn duyệt, và nhường lại cho bạn khi cần người thật.",
    cta: "Dùng thử miễn phí",
    ctaSecondary: "Xem tính năng",
    meta: "Dùng thử Pro 7 ngày, không cần thẻ. Sau đó Free $0, Pro $20 hoặc Business $40.",
    demoLabel: "Ví dụ minh họa",
    demo: {
      customer: "Shop ơi áo thun basic còn size M không? Giá bao nhiêu vậy?",
      bot: "Dạ áo thun basic bên shop còn size M ạ, giá 189.000đ. Bạn cho shop xin số điện thoại và địa chỉ nhận hàng để lên đơn nhé!",
      order: "Đơn mới · 1 × Áo thun basic (M)",
      orderNote: "Chờ chủ shop duyệt",
    },
  },
  features: {
    label: "Tính năng",
    title: "Những việc Nana làm được cho shop của bạn",
    lede: "Chỉ liệt kê những gì đã chạy được hôm nay. Không hứa hẹn thứ chưa có.",
    items: [
      {
        icon: "💬",
        title: "Tự trả lời Messenger từ thông tin shop",
        body: "Bạn dạy Nana bảng giá, khuyến mãi, chính sách giao hàng, đổi trả. Khách hỏi gì, Nana trả lời theo đúng dữ liệu đó và không tự bịa giá. Câu nào chưa có thông tin, Nana không đoán mà chuyển cho bạn.",
      },
      {
        icon: "🗨️",
        title: "Trả lời bình luận và nhắn riêng cho người hỏi giá",
        body: "Khách comment hỏi giá, Nana trả lời công khai ngay dưới bài, đồng thời gửi tin nhắn riêng kèm giá và thông tin sản phẩm. Có lọc bình luận rác và giới hạn số lần tự động với mỗi khách để tránh bị xem là spam.",
      },
      {
        icon: "🧾",
        title: "Lên đơn từ hội thoại, chờ bạn duyệt",
        body: "Khi khách đã cho số điện thoại và món muốn mua, Nana gom lại thành đơn mới trong danh sách đơn. Nana không tự chốt thay bạn: bạn xem, xác nhận rồi chuyển sang giao hàng, hoàn tất hoặc hủy.",
      },
      {
        icon: "🙋",
        title: "Chuyển cho người thật khi cần",
        body: "Khách khiếu nại, muốn gặp nhân viên, hoặc hỏi thứ shop chưa dạy (giờ mở cửa, ship COD, đổi trả...), Nana tạm dừng cuộc trò chuyện đó và báo cho bạn. Bạn nhắn trả lời ngay trong hộp thư của Nana.",
      },
      {
        icon: "📝",
        title: "Soạn nháp, đăng và hẹn giờ bài lên Page",
        body: "Soạn bài trong Nana, đăng ngay hoặc hẹn giờ đăng (từ 10 phút đến 30 ngày sau). Bài nháp nằm đó cho bạn chỉnh sửa cho đến khi bạn bấm đăng.",
      },
      {
        icon: "📊",
        title: "Trợ lý quảng cáo Facebook",
        tag: "Gói Pro và Business",
        body: "Xem tóm tắt hiệu quả quảng cáo theo chiến dịch, nhóm hoặc mẫu quảng cáo (hôm nay đến 30 ngày qua). Nana gợi ý nội dung và đối tượng, rồi tạo bản nháp chiến dịch ở trạng thái TẠM DỪNG để bạn tự bật.",
      },
      {
        icon: "🏦",
        title: "Thanh toán gói bằng VietQR",
        body: "Nâng cấp Pro hoặc Business bằng cách quét mã VietQR và chuyển đúng số tiền VND đã khóa, kèm mã NARNA. Không cần thẻ quốc tế.",
      },
      {
        icon: "✈️",
        title: "Tiện ích Telegram báo tin tức thì",
        tag: "Tùy chọn",
        body: "Bật tiện ích để nhận thông báo Telegram khi có đơn mới, khi có cuộc trò chuyện cần bạn xử lý, hoặc khi sắp hết hạn mức AI. Không bật cũng không ảnh hưởng gì đến phần Facebook.",
      },
    ],
    soon: "Chúng tôi đang phát triển thêm các tích hợp Facebook khác. Tính năng nào sẵn sàng, chúng tôi mới công bố.",
  },
  safety: {
    title: "Quảng cáo luôn tạo ở trạng thái tạm dừng, tiền chỉ tiêu khi bạn bật",
    body: "Đây là chủ đích thiết kế để bạn yên tâm giao việc cho Nana:",
    points: [
      "Mọi chiến dịch, nhóm quảng cáo và quảng cáo Nana tạo ra đều ở trạng thái TẠM DỪNG.",
      "Nana không có chức năng bật, tiếp tục hay tăng chi tiêu quảng cáo. Bạn tự bật trong Meta Ads Manager khi đã kiểm tra.",
      "Ngân sách ngày của bản nháp có mức trần để tránh nhập nhầm số.",
    ],
  },
  how: {
    label: "Cách hoạt động",
    title: "Bắt đầu trong 3 bước",
    steps: [
      {
        title: "Kết nối Page của bạn",
        body: "Đăng nhập Nana và kết nối Facebook Page bạn quản lý. Nana kiểm tra kết nối rồi tự đăng ký nhận tin nhắn và bình luận của Page.",
      },
      {
        title: "Dạy Nana về shop",
        body: "Nhập sản phẩm, giá, khuyến mãi, chính sách giao hàng và đổi trả. Dùng khung “Thử bot” để nhắn thử như khách trước khi cho bot chạy thật.",
      },
      {
        title: "Bot trả lời, bạn duyệt đơn",
        body: "Nana trả lời Messenger và bình luận, gom thông tin khách thành đơn. Bạn chỉ cần vào duyệt đơn và xử lý những cuộc trò chuyện Nana chuyển lại.",
      },
    ],
  },
  pricing: {
    label: "Bảng giá",
    title: "Giá rõ ràng, trả bằng VietQR",
    lede: "Dùng thử Pro 7 ngày, không cần thẻ. Giá niêm yết bằng USD. Gói năm bằng 10 lần giá tháng. Thanh toán VietQR, Nana khóa số tiền VND lúc tạo hóa đơn.",
    plans: [
      {
        id: "free",
        name: "Free",
        price: "$0",
        period: "",
        replies: "Hạn mức AI theo phiên 5 giờ và theo tuần",
        perks: ["1 Facebook Page", "1 chỗ ngồi (chủ shop)", "Trả lời Messenger và bình luận", "Lên đơn và chuyển nhân viên"],
        cta: "Dùng thử miễn phí",
      },
      {
        id: "pro",
        name: "Pro",
        price: "$20",
        period: "/ tháng",
        replies: "Khoảng 10× hạn mức Free · năm $200",
        perks: ["1 Facebook Page", "3 chỗ ngồi", "Voucher, điểm, đăng bài, follow-up", "Trợ lý quảng cáo Facebook"],
        cta: "Dùng thử Pro 7 ngày",
        featured: true,
      },
      {
        id: "business",
        name: "Business",
        price: "$40",
        period: "/ tháng",
        replies: "Khoảng 35× hạn mức Free · năm $400",
        perks: ["3 Facebook Page", "10 chỗ ngồi", "Mọi tính năng Pro", "Hạn mức AI cao hơn cho shop nhiều Page"],
        cta: "Chọn Business",
      },
    ],
    notes: [
      "Nana hiện hạn mức bằng thanh phiên hiện tại và thanh tuần này, không đếm tin nhắn. Hết hạn mức, Nana tạm dừng trả lời tự động và chuyển cuộc trò chuyện cho bạn.",
      "Shop mới được dùng thử Pro 7 ngày. Hết dùng thử, bạn chọn Free, Pro hoặc Business.",
      "Thanh toán bằng VietQR: chuyển đúng số VND đã khóa và ghi mã NARNA do Nana tạo. Giá gói vẫn niêm yết bằng USD.",
    ],
  },
  trust: {
    label: "An toàn & tuân thủ",
    title: "Làm đúng luật chơi của Facebook",
    lede: "Page của bạn là tài sản quan trọng. Nana được xây dựng để không đặt nó vào rủi ro.",
    items: [
      {
        title: "Chỉ dùng API chính thức của Meta",
        body: "Nana kết nối với Page qua Meta Graph API và Messenger Platform. Không giả lập đăng nhập, không lấy tài khoản cá nhân của bạn, không cào dữ liệu.",
      },
      {
        title: "Tôn trọng quy tắc 24 giờ của Messenger",
        body: "Bot chỉ trả lời khi khách chủ động nhắn tới. Tin nhắn bạn gửi từ hộp thư Nana cho khách bị chặn nếu đã quá 24 giờ kể từ tin nhắn cuối của khách.",
      },
      {
        title: "Không spam",
        body: "Nana không có chức năng gửi tin hàng loạt. Bình luận rác bị bỏ qua, và mỗi khách chỉ được tự động phản hồi bình luận tối đa 3 lần mỗi giờ.",
      },
      {
        title: "Giữ kín thông tin truy cập",
        body: "Mã truy cập Page, tài khoản quảng cáo và Telegram được mã hóa khi lưu trữ và không bao giờ trả ngược về giao diện.",
      },
      {
        title: "Dữ liệu khách hàng thuộc về shop",
        body: "Chúng tôi chỉ lưu dữ liệu để trả lời khách và xử lý đơn. Khách có thể yêu cầu xóa dữ liệu qua Facebook hoặc email, chủ shop cũng có thể xóa hội thoại trong Nana.",
      },
      {
        title: "Bạn luôn là người quyết định",
        body: "Đơn hàng do bạn duyệt, quảng cáo do bạn bật, và bạn có thể tiếp quản bất kỳ cuộc trò chuyện nào bất cứ lúc nào.",
      },
    ],
    linksLabel: "Tài liệu pháp lý",
    disclaimer:
      "Nana là sản phẩm độc lập của AVA Investment Group JSC, không phải sản phẩm của Meta và không được Meta bảo trợ hay xác nhận. Facebook, Messenger là nhãn hiệu của Meta Platforms, Inc.",
  },
  faq: {
    label: "Hỏi đáp",
    title: "Câu hỏi thường gặp",
    items: [
      {
        q: "Nana có tự đăng bài hay trả lời trong Nhóm (Group) Facebook không?",
        a: "Không. Facebook không mở API cho công cụ bên thứ ba tự đăng bài hay tự trả lời trong Nhóm, nên Nana không hỗ trợ Nhóm. Nana làm việc với Facebook Page: tin nhắn, bình luận, bài đăng và quảng cáo.",
      },
      {
        q: "Nana có tự tiêu tiền quảng cáo của tôi không?",
        a: "Không. Chiến dịch Nana tạo ra luôn ở trạng thái tạm dừng và Nana không có chức năng bật quảng cáo. Chỉ khi bạn tự bật trong Meta Ads Manager thì quảng cáo mới chạy và mới tốn tiền.",
      },
      {
        q: "Bot báo sai giá cho khách thì sao?",
        a: "Nana chỉ báo giá có trong bảng giá bạn đã nhập, và kiểm tra lại mỗi câu trả lời trước khi gửi. Nếu không tìm thấy giá phù hợp, Nana chuyển cuộc trò chuyện cho bạn thay vì đoán.",
      },
      {
        q: "Khi nào Nana chuyển khách cho tôi?",
        a: "Khi khách khiếu nại hoặc muốn gặp nhân viên, hoặc hỏi về thứ bạn chưa nhập (giờ mở cửa, giao hàng COD, đổi trả, thanh toán...). Nana tạm dừng cuộc trò chuyện đó và báo cho bạn, bạn trả lời ngay trong hộp thư Nana.",
      },
      {
        q: "Hết hạn mức AI của phiên hoặc tuần thì sao?",
        a: "Nana gửi khách một câu báo nhân viên sẽ trả lời, rồi chuyển cuộc trò chuyện cho bạn. Hạn mức phiên làm mới sau khoảng 5 giờ, hạn mức tuần làm mới vào đầu tuần. Bạn cũng có thể nâng cấp Pro hoặc Business để có hạn mức cao hơn.",
      },
      {
        q: "Dữ liệu khách hàng được dùng và xóa thế nào?",
        a: "Dữ liệu chỉ dùng để trả lời khách, xử lý đơn và báo cáo cho chủ shop. Khách có thể gỡ ứng dụng Nana trong cài đặt Facebook hoặc gửi email để yêu cầu xóa, xem hướng dẫn chi tiết tại trang Xóa dữ liệu.",
      },
      {
        q: "Nana hiện hỗ trợ những gì ngoài Facebook?",
        a: "Hiện Nana tập trung vào Facebook Page và quảng cáo Facebook, cộng thêm tiện ích báo tin qua Telegram. Tính năng mới chỉ được công bố khi đã sẵn sàng sử dụng.",
      },
    ],
  },
  final: {
    title: "Thử cho một Page của bạn, miễn phí",
    body: "Dạy Nana vài thông tin về shop, nhắn thử như một khách hàng, rồi quyết định có cho bot chạy thật hay không.",
    cta: "Dùng thử miễn phí",
  },
  links: { privacy: "Chính sách bảo mật", terms: "Điều khoản sử dụng", deletion: "Xóa dữ liệu người dùng", support: "Hỗ trợ" },
};

const en: Content = {
  langName: "English",
  switchLabel: "Language",
  skipNote: "For online shop owners selling on Facebook",
  nav: { features: "Features", how: "How it works", pricing: "Pricing", trust: "Safety & compliance", faq: "FAQ" },
  hero: {
    pill: "Online assistant for Facebook shops",
    title: "Nana watches your Page,",
    accent: "answers customers and collects orders.",
    lede:
      "Messenger messages at midnight, a dozen “how much?” comments piling up, orders copied by hand from the inbox. Nana replies using the shop info you taught it, turns what customers tell it into orders waiting for your approval, and hands over to you whenever a real person is needed.",
    cta: "Try it free",
    ctaSecondary: "See features",
    meta: "Try Pro free for 7 days, no card. Then Free $0, Pro $20, or Business $40.",
    demoLabel: "Illustrative example",
    demo: {
      customer: "Hi, do you still have the basic tee in size M? How much is it?",
      bot: "Yes, the basic tee is in stock in size M at 189,000đ. Could you share your phone number and delivery address so we can create your order?",
      order: "New order · 1 × Basic tee (M)",
      orderNote: "Waiting for owner approval",
    },
  },
  features: {
    label: "Features",
    title: "What Nana can do for your shop",
    lede: "Only what works today. No promises about things that do not exist yet.",
    items: [
      {
        icon: "💬",
        title: "Messenger auto-reply from your shop knowledge",
        body: "You teach Nana your price list, promotions, shipping and return policies. It answers customers from that data only and never invents a price. When it has no information, it does not guess and hands the chat to you.",
      },
      {
        icon: "🗨️",
        title: "Comment replies and DMs for “how much?” comments",
        body: "When a customer comments asking for a price, Nana replies publicly under the post and sends a private message with the price and product details. Spam comments are filtered and each customer is rate-limited to avoid looking like spam.",
      },
      {
        icon: "🧾",
        title: "Orders from conversations, approved by you",
        body: "Once a customer gives a phone number and what they want to buy, Nana collects it into a new order. It never confirms on your behalf: you review it, confirm it, then move it to shipping, completed or canceled.",
      },
      {
        icon: "🙋",
        title: "Human takeover when it matters",
        body: "Complaints, requests for a human, or questions the shop has not covered (opening hours, COD shipping, returns...) pause that conversation and alert you. You reply right from the Nana inbox.",
      },
      {
        icon: "📝",
        title: "Draft, publish and schedule Page posts",
        body: "Write posts in Nana, publish now or schedule between 10 minutes and 30 days ahead. Drafts stay editable until you hit publish.",
      },
      {
        icon: "📊",
        title: "Facebook Ads assistant",
        tag: "Pro and Business",
        body: "See an ad performance summary by campaign, ad set or ad (today up to the last 30 days). Nana suggests copy and audiences, then creates draft campaigns as PAUSED for you to activate yourself.",
      },
      {
        icon: "🏦",
        title: "Pay for a plan with VietQR",
        body: "Upgrade to Pro or Business by scanning a VietQR code and transferring the locked VND amount with the NARNA reference. No international card needed.",
      },
      {
        icon: "✈️",
        title: "Telegram instant-alert add-on",
        tag: "Optional",
        body: "Turn it on to get Telegram alerts for new orders, conversations that need you, and when you are nearing your AI usage limit. Leaving it off does not affect the Facebook features.",
      },
    ],
    soon: "We are building more Facebook integrations. We only announce a feature once it is live.",
  },
  safety: {
    title: "Ads are always created paused. Money is spent only when you switch them on",
    body: "This is deliberate, so you can delegate to Nana with confidence:",
    points: [
      "Every campaign, ad set and ad Nana creates is PAUSED.",
      "Nana has no way to activate, resume or increase ad spend. You switch ads on yourself in Meta Ads Manager after reviewing them.",
      "Draft daily budgets are capped to guard against typos.",
    ],
  },
  how: {
    label: "How it works",
    title: "Get started in 3 steps",
    steps: [
      {
        title: "Connect your Page",
        body: "Sign in to Nana and connect a Facebook Page you manage. Nana verifies the connection and subscribes to the Page's messages and comments.",
      },
      {
        title: "Teach Nana about your shop",
        body: "Enter products, prices, promotions, shipping and return policies. Use the “Test bot” chat to try it as a customer before going live.",
      },
      {
        title: "The bot replies, you approve orders",
        body: "Nana answers Messenger and comments and collects customer details into orders. You just approve orders and handle the conversations Nana hands back.",
      },
    ],
  },
  pricing: {
    label: "Pricing",
    title: "Clear pricing, paid by VietQR",
    lede: "Try Pro free for 7 days, no card. Prices are listed in USD. Yearly billing is 10× the monthly price. Pay by VietQR; Nana locks the VND amount when the invoice is created.",
    plans: [
      {
        id: "free",
        name: "Free",
        price: "$0",
        period: "",
        replies: "AI usage with a 5-hour session bar and a weekly bar",
        perks: ["1 Facebook Page", "1 seat (shop owner)", "Messenger and comment replies", "Order capture and human handoff"],
        cta: "Try it free",
      },
      {
        id: "pro",
        name: "Pro",
        price: "$20",
        period: "/ month",
        replies: "About 10× Free usage · $200 / year",
        perks: ["1 Facebook Page", "3 seats", "Vouchers, points, posts, follow-ups", "Facebook Ads assistant"],
        cta: "Try Pro for 7 days",
        featured: true,
      },
      {
        id: "business",
        name: "Business",
        price: "$40",
        period: "/ month",
        replies: "About 35× Free usage · $400 / year",
        perks: ["3 Facebook Pages", "10 seats", "Every Pro feature", "Higher AI usage for multi-Page shops"],
        cta: "Choose Business",
      },
    ],
    notes: [
      "Nana shows usage as a current-session bar and a weekly bar, without message counts. When a bar is full, Nana pauses auto-replies and hands the conversation to you.",
      "New shops get a 7-day Pro trial. After the trial you choose Free, Pro, or Business.",
      "Pay by VietQR: transfer the locked VND amount and include the NARNA reference Nana generates. Plan prices stay listed in USD.",
    ],
  },
  trust: {
    label: "Safety & compliance",
    title: "Playing by Facebook's rules",
    lede: "Your Page is a valuable asset. Nana is built so it does not put it at risk.",
    items: [
      {
        title: "Official Meta APIs only",
        body: "Nana connects to your Page through the Meta Graph API and Messenger Platform. No simulated logins, no use of your personal account, no scraping.",
      },
      {
        title: "Respects Messenger's 24-hour rule",
        body: "The bot only replies when a customer messages first. Messages you send from the Nana inbox are blocked once more than 24 hours have passed since the customer's last message.",
      },
      {
        title: "No spam",
        body: "Nana has no bulk-messaging feature. Spam comments are ignored, and each customer gets at most 3 automatic comment responses per hour.",
      },
      {
        title: "Credentials stay private",
        body: "Page, ad account and Telegram tokens are encrypted at rest and are never sent back to the interface.",
      },
      {
        title: "Customer data belongs to the shop",
        body: "We only store data to reply to customers and process orders. Customers can request deletion through Facebook or email, and shop owners can delete conversations in Nana.",
      },
      {
        title: "You stay in control",
        body: "You approve orders, you switch ads on, and you can take over any conversation at any time.",
      },
    ],
    linksLabel: "Legal documents",
    disclaimer:
      "Nana is an independent product of AVA Investment Group JSC. It is not a Meta product and is not sponsored or endorsed by Meta. Facebook and Messenger are trademarks of Meta Platforms, Inc.",
  },
  faq: {
    label: "FAQ",
    title: "Frequently asked questions",
    items: [
      {
        q: "Can Nana post or reply inside Facebook Groups?",
        a: "No. Facebook does not offer an API that lets third-party tools post or reply in Groups, so Nana does not support Groups. Nana works with Facebook Pages: messages, comments, posts and ads.",
      },
      {
        q: "Will Nana spend my ad budget on its own?",
        a: "Never. Campaigns Nana creates are always paused and Nana has no way to activate ads. Ads only run, and only cost money, when you switch them on yourself in Meta Ads Manager.",
      },
      {
        q: "What if the bot quotes a wrong price?",
        a: "Nana only quotes prices from the price list you entered, and checks every reply before sending. If it cannot find a matching price, it hands the conversation to you instead of guessing.",
      },
      {
        q: "When does Nana hand a customer over to me?",
        a: "When a customer complains or asks for a human, or asks about something you have not entered (opening hours, COD shipping, returns, payment...). Nana pauses that conversation and alerts you, and you reply from the Nana inbox.",
      },
      {
        q: "What happens when the session or weekly AI usage is used up?",
        a: "Nana sends the customer a short note that staff will reply, then hands the conversation to you. The session bar resets after about 5 hours, and the weekly bar resets at the start of the week. You can also upgrade to Pro or Business for a higher allowance.",
      },
      {
        q: "How is customer data used and deleted?",
        a: "Data is only used to reply to customers, process orders and report to the shop owner. Customers can remove the Nana app in their Facebook settings or email us to request deletion; see the Data deletion page for details.",
      },
      {
        q: "What does Nana support besides Facebook?",
        a: "Today Nana focuses on Facebook Pages and Facebook Ads, plus the Telegram alert add-on. New features are only announced once they are ready to use.",
      },
    ],
  },
  final: {
    title: "Try it on one of your Pages, free",
    body: "Teach Nana a few facts about your shop, chat with it as a customer would, then decide whether to let it go live.",
    cta: "Try it free",
  },
  links: { privacy: "Privacy Policy", terms: "Terms of Service", deletion: "Data deletion", support: "Support" },
};

export const CONTENT: Record<Lang, Content> = { vi, en };
