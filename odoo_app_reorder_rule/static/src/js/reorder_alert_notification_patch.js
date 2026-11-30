/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { notificationService } from "@web/core/notifications/notification_service";
import { playAlertSound } from "./reorder_alert_sound";

// Every pop-up notification shown by Odoo (side toast) now also plays a sound.
patch(notificationService, {
    start() {
        const api = super.start(...arguments);
        const originalAdd = api.add;
        api.add = function () {
            playAlertSound();
            return originalAdd.apply(this, arguments);
        };
        return api;
    },
});
