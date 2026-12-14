import type { Lang } from "./seo";

export type Feature = { icon: string; title: string; body: string; tag?: string };
export type Plan = {
  id: "free" | "pro" | "pro_plus";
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
    title: "NaNa trực Page,",
    accent: "trả lời khách và gom đơn giúp bạn.",
    lede:
      "Khách nhắn Messenger lúc nửa đêm, comment “giá nhiêu shop?” dồn cả chục cái, đơn thì chép tay từ inbox. NaNa trả lời theo đúng thông tin shop bạn đã dạy, gom thông tin khách thành đơn chờ bạn duyệt, và nhường lại cho bạn khi cần người thật.",
    cta: "Dùng thử miễn phí",
    ctaSecondary: "Xem tính năng",
    meta: "Gói Free: 300 tin nhắn AI mỗi tháng, không mất phí.",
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
    title: "Những việc NaNa làm được cho shop của bạn",
    lede: "Chỉ liệt kê những gì đã chạy được hôm nay. Không hứa hẹn thứ chưa có.",
    items: [
      {
        icon: "💬",
        title: "Tự trả lời Messenger từ thông tin shop",
        body: "Bạn dạy NaNa bảng giá, khuyến mãi, chính sách giao hàng, đổi trả. Khách hỏi gì, NaNa trả lời theo đúng dữ liệu đó và không tự bịa giá. Câu nào chưa có thông tin, NaNa không đoán mà chuyển cho bạn.",
      },
      {
        icon: "🗨️",
        title: "Trả lời bình luận và nhắn riêng cho người hỏi giá",
        body: "Khách comment hỏi giá, NaNa trả lời công khai ngay dưới bài, đồng thời gửi tin nhắn riêng kèm giá và thông tin sản phẩm. Có lọc bình luận rác và giới hạn số lần tự động với mỗi khách để tránh bị xem là spam.",
      },
      {
        icon: "🧾",
        title: "Lên đơn từ hội thoại, chờ bạn duyệt",
        body: "Khi khách đã cho số điện thoại và món muốn mua, NaNa gom lại thành đơn mới trong danh sách đơn. NaNa không tự chốt thay bạn: bạn xem, xác nhận rồi chuyển sang giao hàng, hoàn tất hoặc hủy.",
      },
      {
        icon: "🙋",
        title: "Chuyển cho người thật khi cần",
        body: "Khách khiếu nại, muốn gặp nhân viên, hoặc hỏi thứ shop chưa dạy (giờ mở cửa, ship COD, đổi trả...), NaNa tạm dừng cuộc trò chuyện đó và báo cho bạn. Bạn nhắn trả lời ngay trong hộp thư của NaNa.",
      },
      {
        icon: "📝",
        title: "Soạn nháp, đăng và hẹn giờ bài lên Page",
        body: "Soạn bài trong NaNa, đăng ngay hoặc hẹn giờ đăng (từ 10 phút đến 30 ngày sau). Bài nháp nằm đó cho bạn chỉnh sửa cho đến khi bạn bấm đăng.",
      },
      {
        icon: "📊",
        title: "Trợ lý quảng cáo Facebook",
        tag: "Gói Pro trở lên",
        body: "Xem tóm tắt hiệu quả quảng cáo theo chiến dịch, nhóm hoặc mẫu quảng cáo (hôm nay đến 30 ngày qua). NaNa gợi ý nội dung và đối tượng, rồi tạo bản nháp chiến dịch ở trạng thái TẠM DỪNG để bạn tự bật.",
      },
      {
        icon: "🏦",
        title: "Thanh toán gói bằng VietQR",
        body: "Nâng cấp gói bằng cách quét mã VietQR và chuyển khoản đúng nội dung. Không cần thẻ quốc tế.",
      },
      {
        icon: "✈️",
        title: "Tiện ích Telegram báo tin tức thì",
        tag: "Tùy chọn",
        body: "Bật tiện ích để nhận thông báo Telegram khi có đơn mới, khi có cuộc trò chuyện cần bạn xử lý, hoặc khi sắp hết hạn mức tin nhắn. Không bật cũng không ảnh hưởng gì đến phần Facebook.",
      },
    ],
    soon: "Chúng tôi đang phát triển thêm các tích hợp Facebook khác. Tính năng nào sẵn sàng, chúng tôi mới công bố.",
  },
  safety: {
    title: "Quảng cáo luôn tạo ở trạng thái tạm dừng, tiền chỉ tiêu khi bạn bật",
    body: "Đây là chủ đích thiết kế để bạn yên tâm giao việc cho NaNa:",
    points: [
      "Mọi chiến dịch, nhóm quảng cáo và quảng cáo NaNa tạo ra đều ở trạng thái TẠM DỪNG.",
      "NaNa không có chức năng bật, tiếp tục hay tăng chi tiêu quảng cáo. Bạn tự bật trong Meta Ads Manager khi đã kiểm tra.",
      "Ngân sách ngày của bản nháp có mức trần để tránh nhập nhầm số.",
    ],
  },
  how: {
    label: "Cách hoạt động",
    title: "Bắt đầu trong 3 bước",
    steps: [
      {
        title: "Kết nối Page của bạn",
        body: "Đăng nhập NaNa và kết nối Facebook Page bạn quản lý. NaNa kiểm tra kết nối rồi tự đăng ký nhận tin nhắn và bình luận của Page.",
      },
      {
        title: "Dạy NaNa về shop",
        body: "Nhập sản phẩm, giá, khuyến mãi, chính sách giao hàng và đổi trả. Dùng khung “Thử bot” để nhắn thử như khách trước khi cho bot chạy thật.",
      },
      {
        title: "Bot trả lời, bạn duyệt đơn",
        body: "NaNa trả lời Messenger và bình luận, gom thông tin khách thành đơn. Bạn chỉ cần vào duyệt đơn và xử lý những cuộc trò chuyện NaNa chuyển lại.",
      },
    ],
  },
  pricing: {
    label: "Bảng giá",
    title: "Giá rõ ràng, trả bằng VietQR",
    lede: "Bắt đầu miễn phí. Cần nhiều tin nhắn hơn hoặc muốn dùng trợ lý quảng cáo thì nâng cấp ngay trong NaNa.",
    plans: [
      {
        id: "free",
        name: "Free",
        price: "0đ",
        period: "",
        replies: "300 tin nhắn AI / tháng",
        perks: ["1 Page", "Trả lời Messenger và bình luận", "Lên đơn và chuyển nhân viên"],
        cta: "Dùng thử miễn phí",
        featured: true,
      },
      {
        id: "pro",
        name: "Pro",
        price: "299.000đ",
        period: "/ 30 ngày",
        replies: "3.000 tin nhắn AI / tháng",
        perks: ["Tối đa 2 Page", "Trợ lý quảng cáo Facebook", "Mọi tính năng của gói Free"],
        cta: "Bắt đầu với Free, nâng cấp sau",
      },
      {
        id: "pro_plus",
        name: "Pro+",
        price: "599.000đ",
        period: "/ 30 ngày",
        replies: "8.000 tin nhắn AI / tháng",
        perks: ["Tối đa 5 Page", "Trợ lý quảng cáo Facebook", "Mọi tính năng của gói Free"],
        cta: "Bắt đầu với Free, nâng cấp sau",
      },
    ],
    notes: [
      "Mỗi lần NaNa tự trả lời (tin nhắn hoặc tin nhắn riêng từ bình luận) tính là 1 tin nhắn AI. NaNa báo khi bạn dùng tới 80% hạn mức.",
      "Hết hạn mức, NaNa dừng trả lời tự động và chuyển cuộc trò chuyện cho bạn. Hạn mức tính lại mỗi tháng.",
      "Thanh toán bằng chuyển khoản VietQR theo mã nội dung do NaNa tạo. Gói trả phí có thời hạn 30 ngày; hết hạn, tài khoản tự về gói Free.",
    ],
  },
  trust: {
    label: "An toàn & tuân thủ",
    title: "Làm đúng luật chơi của Facebook",
    lede: "Page của bạn là tài sản quan trọng. NaNa được xây dựng để không đặt nó vào rủi ro.",
    items: [
      {
        title: "Chỉ dùng API chính thức của Meta",
        body: "NaNa kết nối với Page qua Meta Graph API và Messenger Platform. Không giả lập đăng nhập, không lấy tài khoản cá nhân của bạn, không cào dữ liệu.",
      },
      {
        title: "Tôn trọng quy tắc 24 giờ của Messenger",
        body: "Bot chỉ trả lời khi khách chủ động nhắn tới. Tin nhắn bạn gửi từ hộp thư NaNa cho khách bị chặn nếu đã quá 24 giờ kể từ tin nhắn cuối của khách.",
      },
      {
        title: "Không spam",
        body: "NaNa không có chức năng gửi tin hàng loạt. Bình luận rác bị bỏ qua, và mỗi khách chỉ được tự động phản hồi bình luận tối đa 3 lần mỗi giờ.",
      },
      {
        title: "Giữ kín thông tin truy cập",
        body: "Mã truy cập Page, tài khoản quảng cáo và Telegram được mã hóa khi lưu trữ và không bao giờ trả ngược về giao diện.",
      },
      {
        title: "Dữ liệu khách hàng thuộc về shop",
        body: "Chúng tôi chỉ lưu dữ liệu để trả lời khách và xử lý đơn. Khách có thể yêu cầu xóa dữ liệu qua Facebook hoặc email, chủ shop cũng có thể xóa hội thoại trong NaNa.",
      },
      {
        title: "Bạn luôn là người quyết định",
        body: "Đơn hàng do bạn duyệt, quảng cáo do bạn bật, và bạn có thể tiếp quản bất kỳ cuộc trò chuyện nào bất cứ lúc nào.",
      },
    ],
    linksLabel: "Tài liệu pháp lý",
    disclaimer:
      "NaNa là sản phẩm độc lập của AVA Investment Group JSC, không phải sản phẩm của Meta và không được Meta bảo trợ hay xác nhận. Facebook, Messenger là nhãn hiệu của Meta Platforms, Inc.",
  },
  faq: {
    label: "Hỏi đáp",
    title: "Câu hỏi thường gặp",
    items: [
      {
        q: "NaNa có tự đăng bài hay trả lời trong Nhóm (Group) Facebook không?",
        a: "Không. Facebook không mở API cho công cụ bên thứ ba tự đăng bài hay tự trả lời trong Nhóm, nên NaNa không hỗ trợ Nhóm. NaNa làm việc với Facebook Page: tin nhắn, bình luận, bài đăng và quảng cáo.",
      },
      {
        q: "NaNa có tự tiêu tiền quảng cáo của tôi không?",
        a: "Không. Chiến dịch NaNa tạo ra luôn ở trạng thái tạm dừng và NaNa không có chức năng bật quảng cáo. Chỉ khi bạn tự bật trong Meta Ads Manager thì quảng cáo mới chạy và mới tốn tiền.",
      },
      {
        q: "Bot báo sai giá cho khách thì sao?",
        a: "NaNa chỉ báo giá có trong bảng giá bạn đã nhập, và kiểm tra lại mỗi câu trả lời trước khi gửi. Nếu không tìm thấy giá phù hợp, NaNa chuyển cuộc trò chuyện cho bạn thay vì đoán.",
      },
      {
        q: "Khi nào NaNa chuyển khách cho tôi?",
        a: "Khi khách khiếu nại hoặc muốn gặp nhân viên, hoặc hỏi về thứ bạn chưa nhập (giờ mở cửa, giao hàng COD, đổi trả, thanh toán...). NaNa tạm dừng cuộc trò chuyện đó và báo cho bạn, bạn trả lời ngay trong hộp thư NaNa.",
      },
      {
        q: "Hết 300 tin nhắn AI của gói Free thì sao?",
        a: "NaNa gửi khách một câu báo nhân viên sẽ trả lời, rồi chuyển cuộc trò chuyện cho bạn. Bạn có thể nâng cấp lên Pro hoặc Pro+ bất cứ lúc nào, hoặc đợi sang tháng mới để hạn mức được tính lại.",
      },
      {
        q: "Dữ liệu khách hàng được dùng và xóa thế nào?",
        a: "Dữ liệu chỉ dùng để trả lời khách, xử lý đơn và báo cáo cho chủ shop. Khách có thể gỡ ứng dụng NaNa trong cài đặt Facebook hoặc gửi email để yêu cầu xóa, xem hướng dẫn chi tiết tại trang Xóa dữ liệu.",
      },
      {
        q: "NaNa hiện hỗ trợ những gì ngoài Facebook?",
        a: "Hiện NaNa tập trung vào Facebook Page và quảng cáo Facebook, cộng thêm tiện ích báo tin qua Telegram. Tính năng mới chỉ được công bố khi đã sẵn sàng sử dụng.",
      },
    ],
  },
  final: {
    title: "Thử cho một Page của bạn, miễn phí",
    body: "Dạy NaNa vài thông tin về shop, nhắn thử như một khách hàng, rồi quyết định có cho bot chạy thật hay không.",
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
    title: "NaNa watches your Page,",
    accent: "answers customers and collects orders.",
    lede:
      "Messenger messages at midnight, a dozen “how much?” comments piling up, orders copied by hand from the inbox. NaNa replies using the shop info you taught it, turns what customers tell it into orders waiting for your approval, and hands over to you whenever a real person is needed.",
    cta: "Try it free",
    ctaSecondary: "See features",
    meta: "Free plan: 300 AI replies per month at no cost.",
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
    title: "What NaNa can do for your shop",
    lede: "Only what works today. No promises about things that do not exist yet.",
    items: [
      {
        icon: "💬",
        title: "Messenger auto-reply from your shop knowledge",
        body: "You teach NaNa your price list, promotions, shipping and return policies. It answers customers from that data only and never invents a price. When it has no information, it does not guess and hands the chat to you.",
      },
      {
        icon: "🗨️",
        title: "Comment replies and DMs for “how much?” comments",
        body: "When a customer comments asking for a price, NaNa replies publicly under the post and sends a private message with the price and product details. Spam comments are filtered and each customer is rate-limited to avoid looking like spam.",
      },
      {
        icon: "🧾",
        title: "Orders from conversations, approved by you",
        body: "Once a customer gives a phone number and what they want to buy, NaNa collects it into a new order. It never confirms on your behalf: you review it, confirm it, then move it to shipping, completed or canceled.",
      },
      {
        icon: "🙋",
        title: "Human takeover when it matters",
        body: "Complaints, requests for a human, or questions the shop has not covered (opening hours, COD shipping, returns...) pause that conversation and alert you. You reply right from the NaNa inbox.",
      },
      {
        icon: "📝",
        title: "Draft, publish and schedule Page posts",
        body: "Write posts in NaNa, publish now or schedule between 10 minutes and 30 days ahead. Drafts stay editable until you hit publish.",
      },
      {
        icon: "📊",
        title: "Facebook Ads assistant",
        tag: "Pro plan and up",
        body: "See an ad performance summary by campaign, ad set or ad (today up to the last 30 days). NaNa suggests copy and audiences, then creates draft campaigns as PAUSED for you to activate yourself.",
      },
      {
        icon: "🏦",
        title: "Pay for your plan with VietQR",
        body: "Upgrade by scanning a VietQR code and transferring with the payment reference. No international card needed.",
      },
      {
        icon: "✈️",
        title: "Telegram instant-alert add-on",
        tag: "Optional",
        body: "Turn it on to get Telegram alerts for new orders, conversations that need you, and when you are nearing your reply quota. Leaving it off does not affect the Facebook features.",
      },
    ],
    soon: "We are building more Facebook integrations. We only announce a feature once it is live.",
  },
  safety: {
    title: "Ads are always created paused. Money is spent only when you switch them on",
    body: "This is deliberate, so you can delegate to NaNa with confidence:",
    points: [
      "Every campaign, ad set and ad NaNa creates is PAUSED.",
      "NaNa has no way to activate, resume or increase ad spend. You switch ads on yourself in Meta Ads Manager after reviewing them.",
      "Draft daily budgets are capped to guard against typos.",
    ],
  },
  how: {
    label: "How it works",
    title: "Get started in 3 steps",
    steps: [
      {
        title: "Connect your Page",
        body: "Sign in to NaNa and connect a Facebook Page you manage. NaNa verifies the connection and subscribes to the Page's messages and comments.",
      },
      {
        title: "Teach NaNa about your shop",
        body: "Enter products, prices, promotions, shipping and return policies. Use the “Test bot” chat to try it as a customer before going live.",
      },
      {
        title: "The bot replies, you approve orders",
        body: "NaNa answers Messenger and comments and collects customer details into orders. You just approve orders and handle the conversations NaNa hands back.",
      },
    ],
  },
  pricing: {
    label: "Pricing",
    title: "Clear pricing, paid by VietQR",
    lede: "Start free. Upgrade inside NaNa when you need more replies or want the ads assistant.",
    plans: [
      {
        id: "free",
        name: "Free",
        price: "0đ",
        period: "",
        replies: "300 AI replies / month",
        perks: ["1 Page", "Messenger and comment replies", "Order capture and human handoff"],
        cta: "Try it free",
        featured: true,
      },
      {
        id: "pro",
        name: "Pro",
        price: "299,000đ",
        period: "/ 30 days",
        replies: "3,000 AI replies / month",
        perks: ["Up to 2 Pages", "Facebook Ads assistant", "Everything in Free"],
        cta: "Start on Free, upgrade later",
      },
      {
        id: "pro_plus",
        name: "Pro+",
        price: "599,000đ",
        period: "/ 30 days",
        replies: "8,000 AI replies / month",
        perks: ["Up to 5 Pages", "Facebook Ads assistant", "Everything in Free"],
        cta: "Start on Free, upgrade later",
      },
    ],
    notes: [
      "Each automatic reply NaNa sends (a message, or a private reply to a comment) counts as 1 AI reply. NaNa alerts you at 80% of your quota.",
      "When the quota runs out, NaNa stops auto-replying and hands conversations to you. The quota resets every month.",
      "Pay by VietQR bank transfer using the reference code NaNa generates. Paid plans last 30 days; when one lapses, the account falls back to Free.",
    ],
  },
  trust: {
    label: "Safety & compliance",
    title: "Playing by Facebook's rules",
    lede: "Your Page is a valuable asset. NaNa is built so it does not put it at risk.",
    items: [
      {
        title: "Official Meta APIs only",
        body: "NaNa connects to your Page through the Meta Graph API and Messenger Platform. No simulated logins, no use of your personal account, no scraping.",
      },
      {
        title: "Respects Messenger's 24-hour rule",
        body: "The bot only replies when a customer messages first. Messages you send from the NaNa inbox are blocked once more than 24 hours have passed since the customer's last message.",
      },
      {
        title: "No spam",
        body: "NaNa has no bulk-messaging feature. Spam comments are ignored, and each customer gets at most 3 automatic comment responses per hour.",
      },
      {
        title: "Credentials stay private",
        body: "Page, ad account and Telegram tokens are encrypted at rest and are never sent back to the interface.",
      },
      {
        title: "Customer data belongs to the shop",
        body: "We only store data to reply to customers and process orders. Customers can request deletion through Facebook or email, and shop owners can delete conversations in NaNa.",
      },
      {
        title: "You stay in control",
        body: "You approve orders, you switch ads on, and you can take over any conversation at any time.",
      },
    ],
    linksLabel: "Legal documents",
    disclaimer:
      "NaNa is an independent product of AVA Investment Group JSC. It is not a Meta product and is not sponsored or endorsed by Meta. Facebook and Messenger are trademarks of Meta Platforms, Inc.",
  },
  faq: {
    label: "FAQ",
    title: "Frequently asked questions",
    items: [
      {
        q: "Can NaNa post or reply inside Facebook Groups?",
        a: "No. Facebook does not offer an API that lets third-party tools post or reply in Groups, so NaNa does not support Groups. NaNa works with Facebook Pages: messages, comments, posts and ads.",
      },
      {
        q: "Will NaNa spend my ad budget on its own?",
        a: "Never. Campaigns NaNa creates are always paused and NaNa has no way to activate ads. Ads only run, and only cost money, when you switch them on yourself in Meta Ads Manager.",
      },
      {
        q: "What if the bot quotes a wrong price?",
        a: "NaNa only quotes prices from the price list you entered, and checks every reply before sending. If it cannot find a matching price, it hands the conversation to you instead of guessing.",
      },
      {
        q: "When does NaNa hand a customer over to me?",
        a: "When a customer complains or asks for a human, or asks about something you have not entered (opening hours, COD shipping, returns, payment...). NaNa pauses that conversation and alerts you, and you reply from the NaNa inbox.",
      },
      {
        q: "What happens after the Free plan's 300 AI replies?",
        a: "NaNa sends the customer a short note that staff will reply, then hands the conversation to you. You can upgrade to Pro or Pro+ at any time, or wait for the quota to reset next month.",
      },
      {
        q: "How is customer data used and deleted?",
        a: "Data is only used to reply to customers, process orders and report to the shop owner. Customers can remove the NaNa app in their Facebook settings or email us to request deletion; see the Data deletion page for details.",
      },
      {
        q: "What does NaNa support besides Facebook?",
        a: "Today NaNa focuses on Facebook Pages and Facebook Ads, plus the Telegram alert add-on. New features are only announced once they are ready to use.",
      },
    ],
  },
  final: {
    title: "Try it on one of your Pages, free",
    body: "Teach NaNa a few facts about your shop, chat with it as a customer would, then decide whether to let it go live.",
    cta: "Try it free",
  },
  links: { privacy: "Privacy Policy", terms: "Terms of Service", deletion: "Data deletion", support: "Support" },
};

export const CONTENT: Record<Lang, Content> = { vi, en };
