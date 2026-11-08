<?php
/**
 * Plugin Name: DreamOS SEO Bridge
 * Description: Lets DreamOS (your own AI agent) read/write Yoast or Rank Math SEO title, meta description and focus keyword through the WordPress REST API, using your application password. Nothing else.
 * Version: 1.0.0
 * Author: Noman (DreamLance IT)
 * License: GPL-2.0-or-later
 * Requires at least: 5.8
 * Requires PHP: 7.4
 */
if (!defined('ABSPATH')) { exit; }

function dreamos_seo_bridge_plugin() {
    if (defined('WPSEO_VERSION')) { return 'yoast'; }
    if (defined('RANK_MATH_VERSION') || class_exists('RankMath')) { return 'rankmath'; }
    return '';
}

add_action('init', function () {
    $keys = array(
        '_yoast_wpseo_title', '_yoast_wpseo_metadesc', '_yoast_wpseo_focuskw',
        'rank_math_title', 'rank_math_description', 'rank_math_focus_keyword',
    );
    foreach (array('post', 'page') as $type) {
        foreach ($keys as $key) {
            register_post_meta($type, $key, array(
                'type'              => 'string',
                'single'            => true,
                'show_in_rest'      => true,
                'sanitize_callback' => 'sanitize_text_field',
                'auth_callback'     => function ($allowed, $meta_key, $post_id) {
                    return current_user_can('edit_post', $post_id);
                },
            ));
        }
    }
});

add_action('rest_api_init', function () {
    register_rest_route('dreamos/v1', '/seo-plugin', array(
        'methods'             => 'GET',
        'permission_callback' => function () { return current_user_can('edit_posts'); },
        'callback'            => function () { return array('plugin' => dreamos_seo_bridge_plugin()); },
    ));
});
