idf_component_register(SRCS "main.c" "rf_c5h.c" "station_seq.c" "led_status.c"
                       REQUIRES esp_phy esp_wifi esp_netif esp_event nvs_flash esp_rom esp_timer esp_hw_support
                                esp_driver_gpio esp_driver_rmt esp_hal_usb)

# the radio owns 0x40820000-0x4084BFFF during the TX: code, data and stacks must stay below (sram_guard.ld)
target_link_libraries(${COMPONENT_LIB} INTERFACE "-T${CMAKE_CURRENT_SOURCE_DIR}/sram_guard.ld")
