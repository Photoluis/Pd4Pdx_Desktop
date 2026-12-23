idf_component_register(SRCS "main.c" "rf_s3.c" "led_status.c"
                       REQUIRES esp_wifi esp_netif esp_event nvs_flash esp_phy esp_timer esp_rom esp_hw_support
                                esp_driver_uart esp_driver_usb_serial_jtag esp_driver_rmt)
