// Local opt-in probe. No session identifiers, extra endpoints or control permissions.
static int64_t wbHomeMs, wbActionMs;
static BOOL WBPhoneTiming(void) {
    return [NSProcessInfo.processInfo.arguments containsObject:@"WB_DESKTOP_PROFILE"];
}
static int64_t WBPhoneMs(void) {
    return (int64_t)(NSDate.date.timeIntervalSince1970 * 1000.0);
}
__attribute__((visibility("default"))) void WBMarkHome(void) {
    if (WBPhoneTiming() && !wbHomeMs) wbHomeMs = WBPhoneMs();
}
__attribute__((visibility("default"))) void WBMarkAction(void) {
    if (WBPhoneTiming()) wbActionMs = WBPhoneMs();
}
static void WBShowPhoneTiming(UIView *view, int64_t ready, int64_t displayed) {
    if (!wbHomeMs || wbActionMs < wbHomeMs || ready < wbActionMs) return;
    // Four 44-bit millisecond clocks with alternating edge marks.
    int64_t times[] = {wbHomeMs, wbActionMs, ready, displayed};
    UIView *strip = [[UIView alloc] initWithFrame:CGRectMake(0, 0, 240, 20)];
    strip.backgroundColor = UIColor.blackColor;
    strip.userInteractionEnabled = NO;
    strip.center = CGPointMake(CGRectGetMidX(view.bounds), 22);
    strip.autoresizingMask = UIViewAutoresizingFlexibleLeftMargin | UIViewAutoresizingFlexibleRightMargin;
    for (int row = 0; row < 4; ++row) {
        uint64_t bits = ((uint64_t)(row + 9) << 44) | (uint64_t)times[row];
        for (int col = 0; col < 48; ++col) {
            if ((bits >> (47 - col)) & 1) {
                CALayer *cell = [CALayer layer];
                cell.backgroundColor = UIColor.whiteColor.CGColor;
                cell.frame = CGRectMake(5 * col, 5 * row, 5, 5);
                [strip.layer addSublayer:cell];
            }
        }
    }
    [view addSubview:strip];
}
