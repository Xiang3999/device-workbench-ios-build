#if !TARGET_OS_TV
- (void)wbStop {
    [_wbBridge stop];
    WBMLCaptureDisable();
    [_wbButton setTitle:@"AI access" forState:UIControlStateNormal];
    _wbButton.backgroundColor = UIColor.darkGrayColor;
}
- (void)wbEnable {
    if (_wbBridge.token) { [self wbStop]; return; }
    if (UIApplication.sharedApplication.applicationState != UIApplicationStateActive || !_wbReady) return;
    __weak StreamFrameViewController *weakSelf = self;
    _wbBridge = [WorkbenchBridge new];
    if (![_wbBridge start:^NSDictionary *(NSString *route, NSDictionary *body) {
        StreamFrameViewController *self = weakSelf;
        if (!self || !self->_wbReady || UIApplication.sharedApplication.applicationState != UIApplicationStateActive) return nil;
        StreamConfiguration *config = self.streamConfig;
        if ([route isEqualToString:@"GET /frame"]) return @{@"authorized":@YES};
        if ([route isEqualToString:@"GET /status"]) {
            uint32_t rtt = 0, variance = 0;
            BOOL known = LiGetEstimatedRttInfo(&rtt, &variance);
            return @{@"ready": @YES, @"peer": config.serverId ?: @"", @"host": config.host ?: @"", @"app": config.appName ?: @"",
                     @"width": @(config.width), @"height": @(config.height), @"fps": @(config.frameRate),
                     @"rtt_ms": known ? @(rtt) : NSNull.null, @"stats": [self->_streamMan getStatsOverlayText] ?: @""};
        }
        if (![route isEqualToString:@"POST /action"] || ![body[@"peer"] isEqual:config.serverId] ||
            ![body[@"width"] isEqual:@(config.width)] || ![body[@"height"] isEqual:@(config.height)]) return nil;
        NSString *name = body[@"name"];
        int rc = -1;
        if ([name isEqual:@"click"] && [body[@"x"] isKindOfClass:NSNumber.class] && [body[@"y"] isKindOfClass:NSNumber.class]) {
            int x = [body[@"x"] intValue], y = [body[@"y"] intValue];
            if (x < 0 || y < 0 || x >= config.width || y >= config.height) return nil;
            rc = LiSendMousePositionEvent(x, y, config.width, config.height);
            if (!rc) {
                int press = LiSendMouseButtonEvent(BUTTON_ACTION_PRESS, BUTTON_LEFT);
                int release = LiSendMouseButtonEvent(BUTTON_ACTION_RELEASE, BUTTON_LEFT);
                rc = press ?: release;
            }
        } else if ([name isEqual:@"type"] && [body[@"text"] isKindOfClass:NSString.class]) {
            NSData *text = [body[@"text"] dataUsingEncoding:NSUTF8StringEncoding];
            if (text.length > 2000 || !text.length) return nil;
            rc = LiSendUtf8TextEvent(text.bytes, (unsigned int)text.length);
        } else if ([name isEqual:@"scroll"] && [body[@"delta"] isKindOfClass:NSNumber.class]) {
            int delta = [body[@"delta"] intValue];
            if (delta < -1000 || delta > 1000) return nil;
            rc = LiSendHighResScrollEvent(delta);
        }
        return @{@"dispatched": @(rc == 0), @"result": @(rc)};
    } host:self.streamConfig.host]) return;
    WBMLCaptureEnable();
    _wbButton.backgroundColor = UIColor.systemGreenColor;
    [_wbButton setTitle:@"AI on" forState:UIControlStateNormal];
    NSString *message = _wbBridge.fingerprint ? [NSString stringWithFormat:@"%@\n%@", _wbBridge.token, _wbBridge.fingerprint] : _wbBridge.token;
    UIAlertController *alert = [UIAlertController alertControllerWithTitle:(_wbBridge.fingerprint ? @"TLS AI access enabled" : @"USB AI access enabled")
                          message:message preferredStyle:UIAlertControllerStyleAlert];
    [alert addAction:[UIAlertAction actionWithTitle:@"Done" style:UIAlertActionStyleDefault handler:nil]];
    [self presentViewController:alert animated:YES completion:nil];
}
- (void)wbShow {
    if (_wbButton) return;
    _wbReady = YES;
    _wbButton = [UIButton buttonWithType:UIButtonTypeSystem];
    _wbButton.translatesAutoresizingMaskIntoConstraints = NO;
    [_wbButton setTitle:@"AI access" forState:UIControlStateNormal];
    [_wbButton setTitleColor:UIColor.whiteColor forState:UIControlStateNormal];
    _wbButton.backgroundColor = UIColor.darkGrayColor;
    _wbButton.layer.cornerRadius = 8;
    [_wbButton addTarget:self action:@selector(wbEnable) forControlEvents:UIControlEventTouchUpInside];
    [self.view addSubview:_wbButton];
    [NSLayoutConstraint activateConstraints:@[
        [_wbButton.trailingAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.trailingAnchor constant:-8],
        [_wbButton.topAnchor constraintEqualToAnchor:self.view.safeAreaLayoutGuide.topAnchor constant:8],
        [_wbButton.widthAnchor constraintEqualToConstant:88],
        [_wbButton.heightAnchor constraintEqualToConstant:32]
    ]];
}
#endif


